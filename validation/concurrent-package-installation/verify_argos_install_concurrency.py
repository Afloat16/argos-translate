"""Exercise simultaneous public installers using an unchanged model archive."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import zlib
import weakref
import gc
from threading import Barrier
import time
import zipfile

source, archive_path, output = map(lambda x: Path(x).resolve(), sys.argv[1:4])
output.mkdir(parents=True, exist_ok=True)
runtime = output / "runtime"
runtime.mkdir(exist_ok=True)
for name in ("DATA", "CACHE", "CONFIG"):
    os.environ[f"XDG_{name}_HOME"] = str(runtime / name)
os.environ["ARGOS_PACKAGES_DIR"] = str(runtime / "packages")
os.environ["ARGOS_CHUNK_TYPE"] = "NONE"
os.environ["ARGOS_INTER_THREADS"] = "1"
os.environ["ARGOS_INTRA_THREADS"] = "1"
sys.path.insert(0, str(source))
import onnxruntime
onnxruntime.disable_telemetry_events()
from argostranslate import package, settings

assert Path(package.__file__).resolve().parent.parent == source
with zipfile.ZipFile(archive_path) as archive:
    metadata_path = next(n for n in archive.namelist() if n.endswith("/metadata.json"))
    metadata = json.loads(archive.read(metadata_path))
metadata["links"] = ["https://data.argosopentech.com/argospm/v1/" + archive_path.name]
# Replay the exact downloaded bytes, without network access. Nothing in the
# cache, installer, extractor, package lock, or archive cleanup is substituted.
package.networking.get_from = lambda urls: archive_path.read_bytes()
results = []
for iteration in range(4):
    # A completed local download is the only shared input. Archive extraction,
    # package-cache invalidation, unlink, and scheduling remain native.
    download_path = package.AvailablePackage(metadata).download()
    assert hashlib.sha256(download_path.read_bytes()).digest() == hashlib.sha256(archive_path.read_bytes()).digest()
    start = Barrier(3)

    def install_one():
        installer = package.AvailablePackage(metadata)
        start.wait(timeout=10)
        then = time.monotonic()
        try:
            installer.install()
            return {"completed": True, "elapsed": time.monotonic() - then}
        except Exception as exc:
            return {"completed": False, "elapsed": time.monotonic() - then,
                    "exception": type(exc).__name__, "message": str(exc)}

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(install_one) for _ in range(2)]
        start.wait(timeout=10)
        row = {"iteration": iteration, "outcomes": [future.result(timeout=60) for future in futures]}
    row["installed"] = [{"from": p.from_code, "to": p.to_code, "version": p.package_version}
                        for p in package.get_installed_packages()]
    results.append(row)
    print(json.dumps(row), flush=True)

# Validate every installed regular file against the untouched archive's CRC.
files_verified = 0
bytes_verified = 0
with zipfile.ZipFile(archive_path) as archive:
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        file_path = settings.package_data_dir / entry.filename
        crc = 0
        with file_path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                crc = zlib.crc32(chunk, crc)
        assert file_path.stat().st_size == entry.file_size
        assert crc == entry.CRC
        files_verified += 1
        bytes_verified += entry.file_size

from argostranslate import translate
text = "Cette application traduit du texte en anglais."
translated_text = translate.translate(text, "fr", "en")
assert translated_text

# Diagnostic for the registry's shared lifetime and bounded retention, separate
# from the public-interface reproduction above. No product operation is mocked.
lock_lifetime = None
if hasattr(package, "_get_install_lock"):
    path = settings.downloads_dir / "verification-unused-lock.argosmodel"
    first_lock = package._get_install_lock(path)
    same_lock = package._get_install_lock(path)
    assert first_lock is same_lock
    reference = weakref.ref(first_lock)
    del same_lock
    with first_lock:
        del first_lock
        gc.collect()
        assert reference() is not None
        assert package._get_install_lock(path) is reference()
    gc.collect()
    assert reference() is None
    lock_lifetime = {"shared_for_same_path": True, "retained_while_in_context": True,
                     "collected_after_context": True, "remaining_registry_entries": len(package._install_locks)}
    assert len(package._install_locks) == 0

report = {"source": str(source),
          "source_package_sha256": hashlib.sha256((source / "argostranslate/package.py").read_bytes()).hexdigest(),
          "installed_integrity": {"files_verified": files_verified, "bytes_verified": bytes_verified, "all_crc_and_sizes_match_original": True},
          "real_translation": {"input": text, "output": translated_text, "sbd": "NONE", "real_ctranslate2": True},
          "lock_lifetime_diagnostic": lock_lifetime, "archive": str(archive_path),
          "archive_sha256": hashlib.sha256(archive_path.read_bytes()).hexdigest(),
          "network_isolation": json.loads(os.environ["ARGOS_VERIFY_NETWORK_ISOLATION"]),
          "substitutions": ["networking.get_from returns original model archive bytes"],
          "results": results}
(output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report), flush=True)
shutil.rmtree(runtime)
