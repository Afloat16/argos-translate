# Bounded paragraph batching verification

Code under test: `7e85c6595efd504af552e39801f33808c7dac5ab`.
Unchanged baseline: `5d65831325b9a7971431e532d2e8c98e0c577090`.

## Real-model reproduction

The driver uses `CachedTranslation(PackageTranslation(...))`, with a warm model
and an empty paragraph cache for each measured request. It also checks that a
subsequent warm cache hit makes no native inference call. The inputs are 24
synthetic natural-language sentences; the one-hypothesis case includes repeated
paragraphs and blank lines. The three-hypothesis case requests all three outputs.

Model: the English–Spanish 1.0 package linked by the official package index:
https://argos-net.com/v1/translate-en_es-1_0.argosmodel

Archive SHA-256: `d698d0ef87ad70d5d184b7fa6965905bf4368f09a2bb9ffb165a79bac96af0c4`.
The archive is 87,503,191 bytes. The model is not included in this branch.

After unpacking the package, run from the same Python 3.12 environment against
separate baseline and patched checkouts. `--package` points to the extracted
`en_es` directory:

```sh
ARGOS_CHUNK_TYPE=NONE ARGOS_INTRA_THREADS=1 \
PYTHONPATH=/path/to/checkout \
python benchmark.py --package /path/to/en_es --repeats 3
```

The environment used CTranslate2 4.9.1, CPU, one worker and one intra-op thread,
beam size 4, and the existing 32-token batch setting. SentencePiece is the real
package tokenizer. `NONE` leaves each input paragraph as one sentence and does
not load the packaged Stanza model.

| Hypotheses | Native calls before → after | Median seconds before → after |
| --- | --- | --- |
| 1 | 25 → 7 | 1.337059486 → 0.708216936 |
| 3 | 24 → 7 | 1.358195519 → 0.678454666 |

Every output string matches byte-for-byte in these cases. The aggregate scores
differ by up to 0.021770478, consistent with the changed floating-point batch
execution; scores are not claimed to be bit-identical. These timings describe
this workload and host, not a general throughput guarantee. The JSON files
include all measured durations, output strings, scores, and native call sizes.

## Other validation

- Twelve new behavioral tests: baseline 6 failed / 6 passed; patch 12 passed.
- The complete explicit offline CI selection plus the docs example: 98 passed
  with `ARGOS_CHUNK_TYPE=NONE`, and 98 passed with `ARGOSTRANSLATE`.
- Tests cover one/three hypotheses, multi-sentence paragraphs, prefix removal,
  blank and whitespace-only paragraphs, repeated paragraphs and previous-cache
  reuse, changed hypothesis counts, incremental tokenization, oversized-block
  lifetimes, failure without cache replacement, and custom-provider overrides.
- Sphinx HTML with `-W --keep-going` succeeds; the generated settings section was
  reviewed. Black and `git diff --check` pass.
- Mypy reports five baseline errors and four on the patch; the remaining four
  diagnostics are all in unchanged files. Isort reports the same three files
  with unchanged import blocks on both versions.

Workspace prefixes in text logs have been normalized to `<workspace>`.
