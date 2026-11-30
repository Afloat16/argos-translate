"""Compare real Argos/Stanza splitting and translation on public French text.

Usage: python verify.py FIXED_CHECKOUT BASE_CHECKOUT ARGOS_PACKAGE_DIR
    STANZA_MODEL_DIR CORPUS_JSON NEW_WORK_DIR
Use a complete installed Argos fr-en package and prepared Stanza fr models.
Run with run_without_network.py. Stanza initialization uses its documented
download_method=None to use prepared local assets inside that isolated process.
Timings exclude initialization and model loading. All measured splitting and
translation uses real models without substituted processing/inference functions.
"""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import statistics
import sys
import time

fixed_root, base_root, package_root, stanza_root, corpus_path, work = [
    Path(value).resolve() for value in sys.argv[1:]
]
work.mkdir(parents=True, exist_ok=False)
for key, suffix in [
    ("XDG_DATA_HOME", "data"),
    ("XDG_CONFIG_HOME", "config"),
    ("XDG_CACHE_HOME", "cache"),
    ("ARGOS_PACKAGES_DIR", "packages"),
]:
    os.environ[key] = str(work / suffix)
os.environ["ARGOS_CHUNK_TYPE"] = "STANZA"
os.environ["ARGOS_MODEL_PROVIDER"] = "OPENNMT"
os.environ["ARGOS_DEVICE_TYPE"] = "cpu"
os.environ["ARGOS_INTER_THREADS"] = "1"
os.environ["ARGOS_INTRA_THREADS"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["DO_NOT_TRACK"] = "1"
sys.path.insert(0, str(fixed_root))

import onnxruntime

# The optional MiniSBD dependency imports ONNX Runtime; this proof uses Stanza.
onnxruntime.disable_telemetry_events()

import ctranslate2
import stanza
import torch
from argostranslate import package, sbd, translate

isolation = json.loads(os.environ["ARGOS_VERIFY_NETWORK_ISOLATION"])
assert isolation["ipv4_tcp_denied"] and isolation["ipv4_udp_denied"] and isolation["ipv6_tcp_denied"]
real_pipeline = stanza.Pipeline


def offline_pipeline(*args, **kwargs):
    kwargs["download_method"] = None
    return real_pipeline(*args, **kwargs)


stanza.Pipeline = offline_pipeline
torch.set_num_threads(1)
spec = importlib.util.spec_from_file_location(
    "argostranslate._baseline_sbd", base_root / "argostranslate/sbd.py"
)
baseline_sbd = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = baseline_sbd
spec.loader.exec_module(baseline_sbd)

runtime_package = work / "packages/fr_en"
runtime_package.mkdir(parents=True)
for name in ["model", "sentencepiece.model", "metadata.json"]:
    (runtime_package / name).symlink_to(package_root / name)
shutil.copytree(stanza_root, runtime_package / "stanza")
pkg = package.Package(runtime_package)
assert (pkg.from_code, pkg.to_code) == ("fr", "en")
source = translate.Language("fr", "French")
target = translate.Language("en", "English")
fixed = translate.PackageTranslation(source, target, pkg)
try:
    translate.StanzaSentencizer = baseline_sbd.StanzaSentencizer
    baseline = translate.PackageTranslation(source, target, pkg)
finally:
    translate.StanzaSentencizer = sbd.StanzaSentencizer

corpus = json.loads(corpus_path.read_text())
texts = corpus["texts"]
assert len(texts) == 32
instances = {"baseline": baseline, "fixed": fixed}
sentence_outputs = {}
token_offsets = {}
expanded_tokens = {}
for name, instance in instances.items():
    pipeline = instance.sentencizer.lazy_pipeline()
    docs = [pipeline(text) for text in texts]
    sentence_outputs[name] = [[sentence.text for sentence in doc.sentences] for doc in docs]
    token_offsets[name] = [
        [(token.text, token.start_char, token.end_char) for sentence in doc.sentences for token in sentence.tokens]
        for doc in docs
    ]
    expanded_tokens[name] = sum(
        len(token.words) > 1 for doc in docs for sentence in doc.sentences for token in sentence.tokens
    )
    print(json.dumps({"phase": "initialized", "mode": name, "processors": list(pipeline.processors)}), flush=True)
assert sentence_outputs["baseline"] == sentence_outputs["fixed"]
assert token_offsets["baseline"] == token_offsets["fixed"]

timings = []
for mode in ["baseline", "fixed", "fixed", "baseline", "baseline", "fixed", "fixed", "baseline"]:
    before = time.perf_counter()
    output = [instances[mode].sentencizer.split_sentences(text) for text in texts]
    elapsed = time.perf_counter() - before
    assert output == sentence_outputs["baseline"]
    timings.append({"mode": mode, "seconds": elapsed})
    print(json.dumps({"phase": "sentence_split", **timings[-1]}), flush=True)

translations = {}
for mode, instance in instances.items():
    # Model loading is explicit and excluded from the sentence-splitting timings.
    instance.hypotheses("Bonjour le monde.", 1)
    translations[mode] = [
        [{"value": result.value, "score": result.score} for result in instance.hypotheses(text, 1)]
        for text in texts
    ]
    print(json.dumps({"phase": "translation", "mode": mode, "documents": len(texts)}), flush=True)
assert translations["baseline"] == translations["fixed"]

alternatives = {}
for mode, instance in instances.items():
    alternatives[mode] = [
        [{"value": result.value, "score": result.score} for result in instance.hypotheses(text, 4)]
        for text in texts[:4]
    ]
assert alternatives["baseline"] == alternatives["fixed"]

medians = {
    mode: statistics.median(row["seconds"] for row in timings if row["mode"] == mode)
    for mode in instances
}
report = {
    "baseline_checkout": str(base_root),
    "fixed_checkout": str(fixed_root),
    "baseline_source_sha256": hashlib.sha256((base_root / "argostranslate/sbd.py").read_bytes()).hexdigest(),
    "fixed_source_sha256": hashlib.sha256((fixed_root / "argostranslate/sbd.py").read_bytes()).hexdigest(),
    "versions": {"stanza": stanza.__version__, "ctranslate2": ctranslate2.__version__, "torch": torch.__version__},
    "telemetry": "ONNX Runtime telemetry disabled via its official API; HF_HUB_DISABLE_TELEMETRY=1 and DO_NOT_TRACK=1 set before library imports.",
    "network_isolation": isolation,
    "cpu_affinity": sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
    "model_hashes": {str(p.relative_to(package_root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (package_root / "model").rglob("*") if p.is_file()},
    "tokenizer_sha256": hashlib.sha256((package_root / "sentencepiece.model").read_bytes()).hexdigest(),
    "stanza_hashes": {str(p.relative_to(runtime_package / "stanza")): hashlib.sha256(p.read_bytes()).hexdigest() for p in (runtime_package / "stanza").rglob("*") if p.is_file()},
    "corpus": {key: value for key, value in corpus.items() if key != "texts"},
    "documents": len(texts),
    "characters": sum(map(len, texts)),
    "sentence_outputs": sentence_outputs["fixed"],
    "sentence_text_and_boundaries_identical": True,
    "original_token_offsets_identical": True,
    "expanded_tokens": expanded_tokens,
    "processors": {mode: list(instance.sentencizer.stanza_pipeline.processors) for mode, instance in instances.items()},
    "split_timings": timings,
    "split_median_seconds": medians,
    "split_time_reduction_fraction": 1 - medians["fixed"] / medians["baseline"],
    "translations": translations["fixed"],
    "translation_text_and_scores_identical": True,
    "four_hypotheses_for_first_four_documents_identical": True,
    "scope": "Real Stanza pipelines and real CTranslate2 CPU inference through PackageTranslation; unmodified original Argos fr-en weights/tokenizer with official Stanza 1.10 assets. Timings cover sentence splitting only, not total translation throughput. A process-local kernel filter denies all networking; Stanza download_method=None uses prepared local assets. Online resource refresh was not validated.",
}
(work / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
print(json.dumps({key: report[key] for key in ["documents", "characters", "processors", "split_median_seconds", "split_time_reduction_fraction", "translation_text_and_scores_identical", "four_hypotheses_for_first_four_documents_identical"]}), flush=True)
