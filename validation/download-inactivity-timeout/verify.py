"""Exercise real HTTP inactivity, mirror fallback and progressive downloads.

Run with the Argos virtualenv:
  python verify_argos_download_timeout.py CHECKOUT MODEL_ARCHIVE INDEX_JSON WORK_DIR
The model archive is the public English-to-Spanish 1.0 package, unchanged.
"""

from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import random
import socket
import subprocess
import sys
import tempfile
from threading import Event, Lock, Thread
import time
import zipfile


MODEL_SHA = "d698d0ef87ad70d5d184b7fa6965905bf4368f09a2bb9ffb165a79bac96af0c4"
INACTIVITY_TIMEOUT = 0.25
WATCHDOG_TIMEOUT = 5


def worker(checkout, archive, index, work, base_url, mode):
    sys.path.insert(0, str(checkout))
    for variable, directory in (
        ("XDG_DATA_HOME", "data"),
        ("XDG_CONFIG_HOME", "config"),
        ("XDG_CACHE_HOME", "cache"),
        ("ARGOS_PACKAGES_DIR", "packages"),
    ):
        os.environ[variable] = str(work / directory)
    os.environ["ARGOS_CHUNK_TYPE"] = "NONE"
    os.environ["ARGOS_DOWNLOAD_TIMEOUT"] = str(INACTIVITY_TIMEOUT)
    os.environ["ARGOS_PACKAGE_INDEX"] = base_url + "/index"
    socket.setdefaulttimeout(None)
    from argostranslate import networking, package, settings

    started = time.monotonic()
    if mode == "mirror":
        with zipfile.ZipFile(archive) as model_zip:
            metadata = json.loads(model_zip.read("en_es/metadata.json"))
        metadata["links"] = [base_url + "/stalled-model", base_url + "/model"]
        # Reproducible existing random.sample order; no network call is mocked.
        random.seed(1)
        model = package.AvailablePackage(metadata)
        path = model.download()
        with path.open("rb") as downloaded:
            digest = hashlib.file_digest(downloaded, "sha256").hexdigest()
        assert digest == MODEL_SHA
        result = {"downloaded_sha256": digest, "bytes": path.stat().st_size}
    elif mode == "progress":
        data = networking.get(base_url + "/progress-model", retry_count=0)
        assert data is not None
        digest = hashlib.sha256(data).hexdigest()
        assert digest == MODEL_SHA
        result = {"downloaded_sha256": digest, "bytes": len(data)}
    else:
        packages = package.get_available_packages()
        data = settings.local_package_index.read_bytes()
        assert data == index.read_bytes()
        result = {"index_sha256": hashlib.sha256(data).hexdigest(), "packages": len(packages)}
    result.update(passed=True, elapsed_seconds=time.monotonic() - started)
    print(json.dumps(result))


def run(checkout, archive, index, work):
    with archive.open("rb") as source:
        assert hashlib.file_digest(source, "sha256").hexdigest() == MODEL_SHA
    index_data = index.read_bytes()
    stop_stalls = Event()
    request_lock = Lock()
    requests = []
    index_requests = 0

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            nonlocal index_requests
            with request_lock:
                requests.append({"path": self.path, "time": time.monotonic()})
                if self.path == "/index/index.json":
                    index_requests += 1
                    attempt = index_requests
            is_index = self.path == "/index/index.json"
            length = len(index_data) if is_index else archive.stat().st_size
            self.send_response(200)
            self.send_header("Content-Length", str(length))
            self.end_headers()
            try:
                if self.path == "/stalled-model" or (is_index and attempt == 1):
                    # The server accepts the connection and starts the response,
                    # then stops making progress until the controller releases it.
                    self.wfile.write(index_data[:1] if is_index else b"P")
                    self.wfile.flush()
                    stop_stalls.wait()
                elif is_index:
                    self.wfile.write(index_data)
                else:
                    with archive.open("rb") as source:
                        while chunk := source.read(6 * 1024 * 1024):
                            self.wfile.write(chunk)
                            self.wfile.flush()
                            if self.path == "/progress-model":
                                time.sleep(0.1)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server_thread = Thread(target=lambda: server.serve_forever(poll_interval=0.05), daemon=True)
    server_thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    cases = []
    try:
        for mode in ("mirror", "progress", "index"):
            case_dir = work / mode
            case_dir.mkdir(parents=True)
            with request_lock:
                request_start = len(requests)
            started = time.monotonic()
            try:
                completed = subprocess.run(
                    [sys.executable, __file__, "--worker", str(checkout), str(archive), str(index), str(case_dir), base_url, mode],
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=WATCHDOG_TIMEOUT,
                )
                (case_dir / "stdout.log").write_text(completed.stdout)
                (case_dir / "stderr.log").write_text(completed.stderr)
                if completed.returncode == 0:
                    result = json.loads(completed.stdout)
                else:
                    result = {"passed": False, "returncode": completed.returncode, "stderr": completed.stderr}
            except subprocess.TimeoutExpired as exc:
                result = {"passed": False, "watchdog_terminated_after_seconds": WATCHDOG_TIMEOUT}
                (case_dir / "stdout.log").write_bytes(exc.stdout or b"")
                (case_dir / "stderr.log").write_bytes(exc.stderr or b"")
            with request_lock:
                recorded = requests[request_start:]
            result.update(mode=mode, wall_seconds=time.monotonic() - started, requests=[x["path"] for x in recorded])
            if result["passed"]:
                if mode == "mirror":
                    assert result["requests"] == ["/stalled-model"] * 4 + ["/model"]
                elif mode == "progress":
                    assert result["elapsed_seconds"] > INACTIVITY_TIMEOUT
                else:
                    assert result["requests"] == ["/index/index.json"] * 2
            cases.append(result)
    finally:
        stop_stalls.set()
        server.shutdown()
        server.server_close()
        server_thread.join()
    result = {
        "checkout": str(checkout),
        "source_sha256": {p: hashlib.sha256((checkout / p).read_bytes()).hexdigest() for p in ["argostranslate/networking.py", "argostranslate/package.py", "argostranslate/settings.py"]},
        "model_sha256": MODEL_SHA,
        "model_bytes": archive.stat().st_size,
        "index_sha256": hashlib.sha256(index_data).hexdigest(),
        "configured_socket_inactivity_seconds": INACTIVITY_TIMEOUT,
        "controller_watchdog_seconds": WATCHDOG_TIMEOUT,
        "cases": cases,
        "scope": "Real loopback HTTP server, real urllib I/O, original public model bytes and official package index. No public site's historical network failure is claimed reproduced.",
    }
    print(json.dumps(result, indent=2))
    return 0 if all(case["passed"] for case in cases) else 1


if sys.argv[1] == "--worker":
    worker(*(Path(arg).resolve() for arg in sys.argv[2:6]), *sys.argv[6:])
else:
    checkout, archive, index, work = (Path(arg).resolve() for arg in sys.argv[1:])
    work.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="run-", dir=work))
    sys.exit(run(checkout, archive, index, work))
