"""Exercise saved spaCy pipelines with the public Argos en->es 1.0 model.

Usage: python verify_argos_spacy_pipeline.py CHECKOUT MODEL_ARCHIVE WORK_DIRECTORY
The model is available at:
https://data.argosopentech.com/argospm/v1/translate-en_es-1_0.argosmodel
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import time
import zipfile


checkout, archive, work = (Path(value).resolve() for value in sys.argv[1:])
work.mkdir(parents=True, exist_ok=True)
for variable, directory in (
    ("XDG_DATA_HOME", "data"),
    ("XDG_CONFIG_HOME", "config"),
    ("XDG_CACHE_HOME", "cache"),
    ("ARGOS_PACKAGES_DIR", "packages"),
):
    os.environ[variable] = str(work / directory)
os.environ["ARGOS_CHUNK_TYPE"] = "NONE"
os.environ["ARGOS_DEVICE_TYPE"] = "cpu"
os.environ["ARGOS_INTRA_THREADS"] = "2"
os.environ["ARGOS_INTER_THREADS"] = "1"
sys.path.insert(0, str(checkout))

import ctranslate2
import spacy

from argostranslate import package, settings, translate


expected_sha = "d698d0ef87ad70d5d184b7fa6965905bf4368f09a2bb9ffb165a79bac96af0c4"
with archive.open("rb") as source:
    archive_sha = hashlib.file_digest(source, "sha256").hexdigest()
assert archive_sha == expected_sha

# Keep the published weights/tokenizer/metadata unchanged. A package author can
# replace its sentence splitter with a serialized, configured spaCy pipeline.
model_source = work / "model_source"
with zipfile.ZipFile(archive) as model_zip:
    for member in model_zip.infolist():
        if member.is_dir():
            continue
        relative = Path(member.filename).relative_to("en_es")
        if relative.parts[0] not in {"model", "metadata.json", "sentencepiece.model"}:
            continue
        target = model_source / relative
        assert target.resolve().is_relative_to(model_source.resolve())
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(model_zip.read(member))

text = "Hello. How are you! I am fine."
settings.chunk_type = settings.ChunkType.SPACY
records = []
for state in ("absent", "enabled", "disabled"):
    package_path = work / f"package_{state}"
    package_path.mkdir(exist_ok=True)
    for source in model_source.rglob("*"):
        if not source.is_file():
            continue
        target = package_path / source.relative_to(model_source)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            os.link(source, target)
    pipeline = spacy.blank("en")
    if state != "absent":
        pipeline.add_pipe("sentencizer", config={"punct_chars": ["!"], "overwrite": True})
        if state == "disabled":
            pipeline.disable_pipe("sentencizer")
    pipeline.to_disk(package_path / "spacy")

    result = {"component_state": state, "input": text}
    started = time.monotonic()
    try:
        translation = translate.PackageTranslation(
            translate.Language("en", "English"),
            translate.Language("es", "Spanish"),
            package.Package(package_path),
        )
        sentences = translation.sentencizer.split_sentences(text)
        expected = ["Hello.", "How are you!", "I am fine."]
        if state != "absent":
            expected = ["Hello. How are you!", "I am fine."]
            component = translation.sentencizer.nlp.get_pipe("sentencizer")
            assert component.punct_chars == {"!"}
            assert component.overwrite is True
        assert sentences == expected
        outputs = translation.hypotheses(text, 1)
        assert len(outputs) == 1 and outputs[0].value.strip()
        assert outputs[0].value != text
        assert isinstance(translation.translator, ctranslate2.Translator)
        result.update(
            passed=True,
            sentences=sentences,
            output=outputs[0].value,
            score=outputs[0].score,
            engine=type(translation.translator).__name__,
            device=translation.translator.device,
            active_components=list(translation.sentencizer.nlp.pipe_names),
        )
        translation.translator.unload_model()
    except Exception as exc:
        result.update(passed=False, exception=type(exc).__name__, message=str(exc))
    result["elapsed_seconds"] = round(time.monotonic() - started, 6)
    records.append(result)

print(
    json.dumps(
        {
            "checkout": str(checkout),
            "source_sha256": hashlib.sha256((checkout / "argostranslate/sbd.py").read_bytes()).hexdigest(),
            "archive_sha256": archive_sha,
            "archive_bytes": archive.stat().st_size,
            "spacy": spacy.__version__,
            "ctranslate2": ctranslate2.__version__,
            "cases": records,
            "limitations": "The official en-es weights and tokenizer are reused unchanged with a locally serialized spaCy splitter. This is not a claim that the official package ships this spaCy pipeline.",
        },
        indent=2,
        ensure_ascii=False,
    )
)
sys.exit(0 if all(record["passed"] for record in records) else 1)
