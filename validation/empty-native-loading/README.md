# Empty native-loading validation

Source base: `5d65831325b9a7971431e532d2e8c98e0c577090`. Source head: `42866ac80df10b88ace13694e45b6938dc250f05`. The upstream patch changes only `argostranslate/translate.py` and `tests/test_translate.py`; this directory is a separate fork validation branch.

## Reproduce

Place these scripts in a work directory containing two checkouts named `argos_empty_probe_work` at the base and `argos_empty_model_work` at the source head. Create `.venv-argos`, install the patched project with `python -m pip install -e argos_empty_model_work`, plus pytest, pytest-socket, Black, isort and mypy. Runtime versions from the actual environment are recorded in `argos_empty_pip_freeze.txt`; it includes unrelated packages inherited from the shared environment, which are not requirements of these probes.

Provide the English→French 1.9 package at `argos_real_probe_packages/en_fr`; the probes do not download models. Verify the weights/tokenizer against `argos_empty_model_manifest.json`. No model weights are included. The scripts create workspace-local Argos data/config/cache directories and use the real installed model, tokenizer and native inference. The CTranslate2 constructor is wrapped only to record timing/RSS and delegates unchanged arguments to the actual native constructor.

Use `ARGOS_CHUNK_TYPE=NONE`, `ARGOS_INTRA_THREADS=2`, `ARGOS_INTER_THREADS=1`, `OMP_NUM_THREADS=2` and default `ARGOS_COMPUTE_TYPE=auto`. The actual native compute type is recorded per result (`int8_float32` here). Set `PYTHONPATH` to the chosen checkout for a single probe, or run `python run_argos_empty_comparison.py` and `python run_argos_empty_rss_validation.py` for paired validation. The scripts assert the imported source path and preserve complete raw errors; only native object addresses are normalized in comparisons.

The boundary script creates separate tiny package fixtures with a missing model, malformed tokenizer or target-prefix metadata, using symlinks to the existing weights where needed. It changes only per-process settings and local fixture directories. The additional `negative_beam_size` case uses -1; Argos's existing `max(N, beam_size)` makes the resulting positive-count native call valid.

`check_argos_empty_gates.py` compares the repository's source checks on both checkouts and the appended regression block. The included full offline-suite log was obtained after the final score-type adjustment. The final regression file was also executed against the exact base module (the imported source path is asserted in the log): nine expected failures and eight passing controls.

## Result and limits

## Problem and change

A cold `translate("", "en", "fr")` request currently constructs the full CTranslate2 model even when sentence splitting and tokenization produce no source tokens. The cached public path does the same for a request consisting only of newline-separated empty paragraphs.

Defer native loading for a cold empty paragraph with a positive hypothesis count and no target prefix. Keep the actual sentence splitter, tokenizer and decoder: when they produce no tokens, return the requested independent hypotheses with the existing empty decoded value, single-leading-space removal and zero-score type. If a custom tokenizer produces tokens from an empty string, pass the prepared tokens into the existing inference helper, so stateful preprocessing still runs exactly once. The native initialization lock and ordinary nonempty path are unchanged.

## Compatibility boundary

This intentionally defers **all validation performed by native model construction or inference** for a request that takes the empty fast path. Invalid model files, device, compute type, thread settings and native inference options can therefore raise on the first request requiring inference instead of on an empty request. It is not a native-model health check. Settings parsing, package/language discovery, sentence splitting and tokenizer/decoder failures still run.

Nonpositive hypothesis counts, target prefixes, whitespace-only strings containing spaces/tabs, and custom empty-string tokens retain the native path. A negative configured beam size already becomes a positive beam through `max(num_hypotheses, settings.beam_size)` for these positive-count calls; that behavior is unchanged. The real-model boundary checks preserve missing-language/route and tokenizer failures and the same nonempty-input errors for invalid native settings.

## Real-model measurements and trade-off

The existing official English→French 1.9 model was tested through the public API on Linux/Python 3.12.16 with CTranslate2 4.9.1, `ARGOS_CHUNK_TYPE=NONE`, one inter-op thread and two intra-op threads. These are cold translator instances in new processes with the model files available locally. Each median below uses four baseline and four patched processes in ABBAABBA order; imports are outside the call timer. Peak RSS increases are relative to the process immediately before translation.

| Request | Median call time, ms (before → after) | Median peak RSS increase, KiB (before → after) |
| --- | ---: | ---: |
| Empty string, 1 hypothesis | 351.74 → 34.14 | 124248 → 8856 |
| Three newlines, 4 hypotheses | 333.21 → 45.04 | 124114 → 8850 |

The patched empty requests never construct the native translator. There is a measurable memory-order trade-off when content arrives later: loading SentencePiece first changes the RSS retained after native model loading in this environment. Three fresh-process pairs per scenario gave these median **call-end RSS increases**, not just transient peaks:

| Scenario | Call-end RSS increase, KiB (before → after) |
| --- | ---: |
| Ordinary nonempty request | 99948 → 99944 |
| Nonempty request beginning with a blank paragraph | 100000 → 134416 |
| Empty request followed by a nonempty request | 99952 → 134356 |

The last two cases retain about 33.6 MiB more here. Their output is unchanged and the native model is still constructed exactly once. This change benefits empty probes/batches that do not need a model; it does not claim lower memory use or faster inference after content needs translation.

## Validation

- Seventeen new model-free cases: unchanged base **9 failed / 8 passed**; patched cases pass. They cover public empty/newline requests, independent hypotheses and exact score types, decoder behavior, empty→mixed content, stateful preprocessing once, nonpositive counts, prefixes/whitespace and error boundaries.
- Required offline CI selection: **102 passed**, with sockets disabled. Existing lazy-initialization and concurrent-inference tests are included.
- Thirty-four fresh-process real-model records compare empty, newline, whitespace, normal and mixed requests, including four-candidate values/scores and nonpositive counts. Outputs and scores match; native error text is compared with only its per-process object address normalized.
- Twenty-two real boundary cases per version include invalid device, compute type, intra/inter threads and batch size, missing model, invalid tokenizer, missing languages, target-prefix output and the negative-beam control. Six empty native-validation cases are intentionally deferred; their nonempty counterparts retain the same errors.
- Eighteen further fresh-process records verify the RSS trade-off and one native construction for ordinary content, leading-empty content and empty→content sequences.
- Full source/setup Black checks pass. Added tests pass Black/isort. Mypy reports the same five existing errors in four files as the base; default isort reports the same three existing source files. `git diff --check` passes.

```sh
ARGOS_CHUNK_TYPE=NONE python -m pytest --disable-socket -v \
  tests/test_package.py tests/test_tokenizer.py tests/test_translate.py \
  tests/test_cache_concurrency.py
```

The JSON files and logs in this directory are the underlying evidence.
