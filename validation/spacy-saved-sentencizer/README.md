# Serialized spaCy sentencizer regression

Source: `68cdfa4384139601bd643685f224f82abcd8888e`; baseline: `5d65831325b9a7971431e532d2e8c98e0c577090`.

Python 3.12, spaCy 3.8.18, CTranslate2 4.9.1, SentencePiece 0.2.3, CPU, two intra-op threads. Install the checkout and its runtime dependencies in a virtual environment, together with `pytest pytest-socket`.

Download the public [English to Spanish 1.0 model](https://data.argosopentech.com/argospm/v1/translate-en_es-1_0.argosmodel). The script checks archive SHA256 `d698d0ef87ad70d5d184b7fa6965905bf4368f09a2bb9ffb165a79bac96af0c4` before extracting the published weights, tokenizer and metadata. Each disposable package replaces the packaged Stanza splitter with a serialized spaCy pipeline, keeping the translation weights and tokenizer byte-for-byte unchanged. The published model itself does not contain the test spaCy pipeline.

```sh
python validation/spacy-saved-sentencizer/verify.py /absolute/path/to/checkout /absolute/path/to/translate-en_es-1_0.argosmodel /absolute/path/to/disposable-directory
```

Run against a checkout at the baseline and one at the source revision. The baseline succeeds for the missing-component control, then fails with spaCy E007 for the enabled and disabled saved-component cases. The source passes all three using real CTranslate2 CPU inference, preserving custom punctuation and overwrite settings. Inspect the JSON for the actual translations and source-file hashes. The script isolates Argos settings/data/cache inside the disposable directory and imports with `NONE` before selecting `SPACY`, so it does not exercise the separate import-time fallback download problem.

Offline unit suite (use isolated XDG data/config/cache directories):

```sh
ARGOS_CHUNK_TYPE=ARGOSTRANSLATE python -m pytest --disable-socket -q tests/test_package.py tests/test_tokenizer.py tests/test_translate.py tests/test_cache_concurrency.py
```

Result: 91 passed. The six saved-pipeline cases alone fail 4/pass 2 on the baseline, then pass all 6. Black on all 16 formatted source files and `git diff --check` pass. Mypy 2.4.1 reports the same five existing errors on baseline and source; isort 9.0.2 reports the same three existing files. Exact baseline comparison is retained in `gate-comparison.json`.
