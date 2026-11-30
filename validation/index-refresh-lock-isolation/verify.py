"""Translate with a real model while a real HTTP package-index refresh progresses.

Usage: python verify.py CHECKOUT MODEL_ARCHIVE INDEX_JSON NEW_WORK_DIR
The server sends one byte every 20 ms until the translation finishes or a
two-second observation window expires, then sends the remaining index bytes.
"""

from concurrent.futures import ThreadPoolExecutor, TimeoutError
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from threading import Event, Thread
import time

checkout, archive, index_path, work = [Path(value).resolve() for value in sys.argv[1:]]
work.mkdir(parents=True, exist_ok=False)
for variable, relative in [
    ("XDG_DATA_HOME", "data"),
    ("XDG_CONFIG_HOME", "config"),
    ("XDG_CACHE_HOME", "cache"),
    ("ARGOS_PACKAGES_DIR", "packages"),
]:
    os.environ[variable] = str(work / relative)
os.environ["ARGOS_CHUNK_TYPE"] = "NONE"
os.environ["ARGOS_MODEL_PROVIDER"] = "OPENNMT"
os.environ["ARGOS_INTER_THREADS"] = "1"
os.environ["ARGOS_INTRA_THREADS"] = "1"
os.environ["ARGOS_DEVICE_TYPE"] = "cpu"
sys.path.insert(0, str(checkout))

from argostranslate import package, settings, translate

package.install_from_path(archive)
control = translate.translate("Hello world!", "en", "es")
payload = index_path.read_bytes()
started, release = Event(), Event()
state = {"requests": 0, "progress_chunks": 0}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        assert self.path == "/index.json"
        state["requests"] += 1
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        offset = 0
        while offset < len(payload) and not release.is_set():
            self.wfile.write(payload[offset : offset + 1])
            self.wfile.flush()
            offset += 1
            state["progress_chunks"] += 1
            started.set()
            release.wait(0.02)
        self.wfile.write(payload[offset:])
        self.wfile.flush()

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = Thread(target=server.serve_forever, daemon=True)
thread.start()
settings.remote_package_index = f"http://127.0.0.1:{server.server_port}/index.json"
sentence = "This application translates text into Spanish."
inference_started = Event()


def infer():
    inference_started.set()
    before = time.perf_counter()
    result = translate.translate(sentence, "en", "es")
    return {"translation": result, "seconds": time.perf_counter() - before}


try:
    with ThreadPoolExecutor(max_workers=2) as pool:
        refresh = pool.submit(package.update_package_index)
        assert started.wait(5), "The server did not start the index response"
        inference = pool.submit(infer)
        try:
            assert inference_started.wait(5)
            try:
                result = inference.result(timeout=2)
                completed_while_downloading = True
            except TimeoutError:
                completed_while_downloading = False
            still_refreshing = not refresh.done()
            progress_before_release = state["progress_chunks"]
        finally:
            release.set()
        result = inference.result(timeout=30)
        refresh.result(timeout=5)
    assert settings.local_package_index.read_bytes() == payload
    # A normal foreground call after the refresh must produce the same text.
    translate.get_translation_from_codes("en", "es").cache.clear()
    expected = translate.translate(sentence, "en", "es")
    assert expected == result["translation"]
finally:
    release.set()
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)

report = {
    "checkout": str(checkout),
    "source_sha256": hashlib.sha256((checkout / "argostranslate/package.py").read_bytes()).hexdigest(),
    "model_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
    "model_bytes": archive.stat().st_size,
    "index_sha256": hashlib.sha256(payload).hexdigest(),
    "control_translation": control,
    "input": sentence,
    "observation_seconds": 2,
    "completed_while_downloading": completed_while_downloading,
    "index_was_still_downloading_before_release": still_refreshing,
    "index_progress_chunks_before_release": progress_before_release,
    "index_requests": state["requests"],
    "index_packages": len(package.get_available_packages()),
    "foreground_output_matches": expected == result["translation"],
    **result,
    "scope": "Actual CTranslate2 CPU inference through the public translate() API, concurrently with a real progressively delivered loopback HTTP package index. No mocked network, model, package, or translation implementation.",
}
(work / "result.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
