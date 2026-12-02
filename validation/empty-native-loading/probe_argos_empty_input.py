"""Measure unmodified public Argos translation with the existing real model."""
from pathlib import Path
import argparse
import gc
import json
import os
import resource
import time

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("ARGOS_CHUNK_TYPE", "NONE")
os.environ.setdefault("ARGOS_PACKAGES_DIR", str(ROOT / "argos_real_probe_packages"))
os.environ.setdefault("XDG_DATA_HOME", str(ROOT / "argos-test-data"))
os.environ.setdefault("XDG_CONFIG_HOME", str(ROOT / "argos-test-config"))
os.environ.setdefault("XDG_CACHE_HOME", str(ROOT / "argos-test-cache"))
os.environ.setdefault("ARGOS_INTRA_THREADS", "2")
os.environ.setdefault("OMP_NUM_THREADS", "2")

from argostranslate import translate
import ctranslate2

parser = argparse.ArgumentParser()
parser.add_argument("--case", choices=["empty", "newlines", "spaces", "hello", "mixed", "empty_then_hello"], required=True)
parser.add_argument("--hypotheses", type=int, default=1)
args = parser.parse_args()
texts = {
    "empty": "",
    "newlines": "\n\n\n",
    "spaces": "  \t  ",
    "hello": "Hello world!",
    "mixed": "\nHello world!\n\nThe train arrives at five.\n",
    "empty_then_hello": ["", "Hello world!"],
}
def current_rss_kib():
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") // 1024

native_constructor = ctranslate2.Translator
constructors = []

def measure_native_constructor(*args, **kwargs):
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    started = time.perf_counter()
    result = native_constructor(*args, **kwargs)
    constructors.append({
        "seconds": time.perf_counter() - started,
        "peak_rss_before_kib": before,
        "peak_rss_after_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "compute_type": result.compute_type,
        "model_path": kwargs.get("model_path"),
    })
    return result

ctranslate2.Translator = measure_native_constructor
translate.get_installed_languages.cache_clear()
gc.collect()
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
current_before = current_rss_kib()
started = time.perf_counter()
after_empty = None
try:
    if args.case == "empty_then_hello":
        first = translate.translate("", "en", "fr")
        after_empty = {"value": first, "current_rss_kib": current_rss_kib(), "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, "native_constructors": len(constructors)}
        rendered = {"value": translate.translate("Hello world!", "en", "fr")}
    elif args.hypotheses == 1:
        result = translate.translate(texts[args.case], "en", "fr")
        rendered = {"value": result}
    else:
        t = translate.get_translation_from_codes("en", "fr")
        result = t.hypotheses(texts[args.case], args.hypotheses)
        rendered = [{"value": h.value, "score": h.score} for h in result]
    error = None
except Exception as exc:
    rendered = None
    error = {"type": type(exc).__name__, "message": str(exc)}
print(json.dumps({
    "source_file": translate.__file__, "ctranslate2": ctranslate2.__version__,
    "case": args.case, "input": texts[args.case], "num_hypotheses": args.hypotheses,
    "seconds": time.perf_counter() - started,
    "peak_rss_before_kib": before,
    "current_rss_before_kib": current_before,
    "current_rss_after_kib": current_rss_kib(),
    "peak_rss_after_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    "native_constructors": constructors, "result": rendered, "error": error,
    "after_empty": after_empty,
}, ensure_ascii=False), flush=True)
