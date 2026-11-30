# Stanza sentence-only pipeline verification

Source: `b12e9ec7a27908e6057617ad2530e11bd8e6ea67`.
Tested tree: `717370bbc3ec4821d52829388874adec59477b48`.
Baseline: `5d65831325b9a7971431e532d2e8c98e0c577090`.

Argos consumes `sentence.text` from Stanza. Stanza's normal `tokenize` selection
automatically adds multi-word-token expansion when the language's default
package has it. The patch explicitly selects the default tokenizer with an
empty MWT selection, with `package=None` to avoid adding unrelated package
processors. It preserves sentence segmentation and does not request word-level
linguistic annotations that Argos never consumes.

## Real models and natural text

The recorded comparison uses the first 32 development-set sentences from
UD_French-GSD revision `7110d4660ba088b630eb5928a6a1d35523898e05`, comprising
3,912 characters. This is the unchanged natural-language text in `corpus.json`;
see `BENCHMARK-DATA-LICENSE.md` for required attribution and licensing.

The actual Stanza 1.10.1 French tokenizer/MWT assets are small official models.
The complete Argos French–English model's original weights and SentencePiece
tokenizer are used for inference:

- Archive: <https://data.argosopentech.com/argospm/v1/translate-fr_en-1_9.argosmodel>
- Bytes: `66585033`.
- Archive SHA-256: `3b3052fee6bb1e8e8e632a26a723eb2a2c7710dfe73ba61ffd9b83e85d4f14c1`.
- Per-file model/tokenizer/resource hashes are in `real-model.json`.

The original Argos weights/tokenizer are unchanged. The runtime package uses
the official Stanza 1.10 assets prepared with its downloader, rather than the
older Stanza resource snapshot bundled inside that historical Argos archive.

## Recorded results

Environment: Linux; Python 3.12; Stanza 1.10.1; CTranslate2 4.9.1 CPU;
PyTorch 2.6.0+cpu; CPU affinity 2; one Torch/intra-op thread and one CTranslate2
worker. Both pipelines were initialized and warmed before timings.

| Result | Baseline | Patch |
| --- | --- | --- |
| Loaded Stanza processors | tokenize, mwt | tokenize |
| Multi-word tokens expanded | 22 | 0 |
| Median time for splitting all 32 inputs | 0.198660 s | 0.099272 s |
| Sentence text and boundaries | Identical | Identical |
| Original token character offsets | Identical | Identical |
| All 32 translated texts and scores | Identical | Identical |
| Four hypotheses for each of the first four inputs | Identical | Identical |

The split-time comparison uses the recorded order **ABBAABBA**, with four
observations of each implementation. Median splitting time decreases by
**50.0% in this CPU/corpus/model scenario**. Raw timing rows are retained.
This is not an end-to-end translation-throughput claim. Word-level expansion
is intentionally absent; Argos returns sentence text, and the translation
results and scores were checked through its real `PackageTranslation` path.

## Reproducing offline

Use the Argos development environment with its optional `stanza==1.10.1`
dependency. Obtain/extract the archive above and prepare the official French
tokenize/MWT assets in a dedicated model directory. For example, before the
offline run:

```sh
HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1 python -c "import stanza; stanza.download('fr', model_dir='/path/to/stanza-models', processors='tokenize,mwt')"
```

Then run the actual comparison on Linux with libseccomp available:

```sh
taskset -c 2 python run_without_network.py verify.py /path/to/fixed /path/to/base /path/to/extracted/translate-fr_en-1_9 /path/to/stanza-models corpus.json /path/to/new-output
```

The output directory must be new. The sandbox only tightens the current
process's capabilities: `NO_NEW_PRIVS` and synchronized seccomp filters deny
network socket creation/connection/send/receive and io_uring entry points for
all threads and descendants. IPv4 TCP/UDP and IPv6 TCP denial is self-checked
before the target imports. It does not require elevated privileges or change
host network configuration. See `network-selfcheck.json` and the raw run log.

Inside that process, the harness supplies Stanza's documented
`download_method=None` so it reads the already-prepared local assets. Actual
Stanza processing and CTranslate2 inference are unchanged. ONNX Runtime's
official telemetry-disable API and the Hugging Face telemetry opt-outs are
also set. **Normal online resource refresh was not validated.** These are
test-harness controls; they are not part of the proposed product change.

## Tests and repository checks

The eight new model-free cases use Stanza's actual processor-parameter parser
and model-plan builder. They cover metadata with/without MWT and the existing
language aliases. On the unchanged base: **4 failed, 4 passed**. In the final
checkout, all four existing offline CI files pass: **93 passed** with the
optional Stanza dependency installed. Those eight cases skip if Stanza is not
installed; the default package keeps Stanza optional.

```sh
ARGOS_CHUNK_TYPE=ARGOSTRANSLATE python run_without_network.py run_source_tests.py /path/to/fixed /path/to/fixed --disable-socket -q tests/test_package.py tests/test_tokenizer.py tests/test_translate.py tests/test_cache_concurrency.py
ARGOS_CHUNK_TYPE=ARGOSTRANSLATE python run_without_network.py run_source_tests.py /path/to/base /path/to/fixed --disable-socket -q tests/test_cache_concurrency.py -k stanza_sentence_pipeline
```

Set XDG/Argos paths to an owned test directory before running the tests. The
source driver imports and verifies the selected implementation before pytest
loads the test checkout. The exact successful and failing logs are retained.
Python 3.12 was used; CI's Python 3.11 was not separately installed.

Black passes for all 16 source/setup files and `git diff --check` passes. Mypy
retains the same five baseline errors, and isort retains the same three
baseline files. Both complete compared logs are included. The optional UCX VFS
socket warning in this constrained environment did not stop the completed
model or unit-test runs. No all-gates-green claim is made.
