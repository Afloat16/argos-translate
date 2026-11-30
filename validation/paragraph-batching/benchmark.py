"""Measure uncached paragraph translation with an already-downloaded package."""

import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

import ctranslate2

from argostranslate import package, settings, translate


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--package", type=Path, required=True)
parser.add_argument("--repeats", type=int, default=3)
args = parser.parse_args()
if args.repeats < 1:
    parser.error("--repeats must be positive")
pkg = package.Package(args.package)
local = translate.PackageTranslation(
    translate.Language(pkg.from_code, pkg.from_name),
    translate.Language(pkg.to_code, pkg.to_name),
    pkg,
)
local.translate("Hello world.")
model = local.translator


class Recorder:
    def __init__(self):
        self.calls = []

    def translate_batch(self, sentences, **kwargs):
        self.calls.append(
            {"sentences": len(sentences), "tokens": sum(map(len, sentences))}
        )
        return model.translate_batch(sentences, **kwargs)


recorder = Recorder()
local.translator = recorder
cached = translate.CachedTranslation(local)
texts = [
    f"{name} {action}."
    for name in ["Alice", "Bob", "Carol", "David"]
    for action in [
        "is reading a book in the garden",
        "walked to the market this morning",
        "will visit the museum tomorrow",
        "opened the blue door",
        "cooked dinner for the family",
        "works in a small office near the river",
    ]
]
report = {
    "ctranslate2": ctranslate2.__version__,
    "package_version": pkg.package_version,
    "chunk_type": settings.chunk_type.name,
    "batch_size": settings.batch_size,
    "beam_size": settings.beam_size,
    "inter_threads": settings.inter_threads,
    "intra_threads": settings.intra_threads,
    "results": {},
}
for count in [1, 3]:
    document = "\n".join(texts if count == 3 else ["", *texts, "", texts[0], ""])
    seconds = []
    for _ in range(args.repeats):
        cached.cache = {}
        recorder.calls.clear()
        start = time.perf_counter()
        hypotheses = cached.hypotheses(document, count)
        seconds.append(time.perf_counter() - start)
    recorder.calls.clear()
    warm = cached.hypotheses(document, count)
    assert not recorder.calls
    assert [h.value for h in warm] == [h.value for h in hypotheses]
    report["results"][str(count)] = {
        "seconds": seconds,
        "median_seconds": statistics.median(seconds),
        "source_sha256": hashlib.sha256(document.encode()).hexdigest(),
        "output": [h.value for h in hypotheses],
        "scores": [h.score for h in hypotheses],
    }
    cached.cache = {}
    recorder.calls.clear()
    cached.hypotheses(document, count)
    report["results"][str(count)]["backend_calls"] = list(recorder.calls)
print(json.dumps(report, ensure_ascii=False, indent=2))
