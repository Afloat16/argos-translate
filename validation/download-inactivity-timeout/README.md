# Download inactivity regression

Source: `9d004a4c4bd97b3db62270edbe95fe610d13cbef`; baseline: `5d65831325b9a7971431e532d2e8c98e0c577090`.

## Real HTTP reproduction

Use Python 3.12 with the checkout and its runtime dependencies installed. Download the public [English to Spanish 1.0 model](https://data.argosopentech.com/argospm/v1/translate-en_es-1_0.argosmodel) (87,503,191 bytes), then run:

```sh
python validation/download-inactivity-timeout/verify.py \
  /absolute/path/to/checkout \
  /absolute/path/to/translate-en_es-1_0.argosmodel \
  validation/download-inactivity-timeout/official-index.json \
  /absolute/path/to/disposable-directory
```

The script checks archive SHA256 `d698d0ef87ad70d5d184b7fa6965905bf4368f09a2bb9ffb165a79bac96af0c4`. It starts a real loopback HTTP server and uses the actual Argos/urllib download paths without mocking network calls. Original official model bytes and the official index snapshot are served unchanged. Each subprocess uses isolated Argos settings and cache directories. The model cache is written by `AvailablePackage.download()`.

The test setting is 0.25 seconds of socket inactivity. The baseline ignores it: after sending a partial response, both the first model mirror and the first index request remain stuck until a separate five-second controller watchdog terminates the subprocess. That termination is an observation limit, not an application timeout.

On the source revision, the first mirror exhausts the unchanged four attempts, then the working mirror returns the entire model with the same checksum in 1.455 seconds. The index retries once and loads all 100 entries in 0.258 seconds. A continuously progressing model takes 1.565 seconds, exceeding the configured 0.25 seconds while succeeding; this demonstrates that the setting is not a total-transfer deadline.

These observations reproduce controlled HTTP inactivity. They do not claim to establish the network cause of the historical public-site report in #461. DNS resolution is outside Python's socket-operation timeout.

## Offline regression and gates

The four CI files plus the documentation example check pass: 103 tests total (102 unit tests + one docs check). The 17 new setting/timeout tests fail on the unchanged baseline.

```sh
ARGOS_CHUNK_TYPE=ARGOSTRANSLATE python -m pytest --disable-socket -q \
  tests/test_package.py tests/test_tokenizer.py \
  tests/test_translate.py tests/test_cache_concurrency.py tests/test_docs.py
python -m sphinx -W --keep-going -b html docs docs/_build/html
black --check argostranslate setup.py
git diff --check
```

The warning-as-error Sphinx build, Black (16 files), and diff check pass. The generated settings page and its homepage navigation link were inspected. Mypy 2.4.1's five errors and isort 9.0.2's three file errors exactly match the verified clean baseline. Those pre-existing failures are retained rather than represented as a fully green gate.
