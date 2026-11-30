# Local translation during package-index refresh

Source commit: `547144809cc35d83a70a27332bb802787c11b728`.
Tested source tree: `b345389bb0da350c2290821edd989eba9fcea576`.
Independent upstream base: `5d65831325b9a7971431e532d2e8c98e0c577090`.

The package index describes available downloads. Refreshing it does not modify
installed models or the cached language graph. The original implementation
holds the graph's `package_lock` for the complete network transfer, so even a
cached public `translate()` lookup waits for an unrelated download. The patch
uses a separate reentrant lock for index refreshes. Concurrent refreshes remain
serialized, and installed-model/cache publication retains its existing lock.

## Actual inference and HTTP reproduction

```sh
python verify.py /path/to/source /path/to/translate-en_es-1_0.argosmodel official-index.json /path/to/new-output
```

The output directory must be new. The script isolates Argos data, configuration,
cache, and packages beneath it; installs the archive using the real package API;
warms the real model; and starts a loopback HTTP server. The server sends index
bytes every 20 ms while a second thread invokes the public translation API. It
sends the remaining index when translation finishes or the two-second
observation window expires. No HTTP, model, or translation implementation is
mocked. The full model is about 87.5 MB, with additional installation space
required. No language-model download occurs during inference.

Use the original public model:

- URL: <https://data.argosopentech.com/argospm/v1/translate-en_es-1_0.argosmodel>
- Bytes: `87503191`.
- SHA-256: `d698d0ef87ad70d5d184b7fa6965905bf4368f09a2bb9ffb165a79bac96af0c4`.
- Included official index snapshot SHA-256:
  `670682444a86863930d97c38287cd3a6a472b01e77dc66e48917c1735b21d0cb`.

Observed environment: Linux, Python 3.12, CTranslate2 4.9.1 CPU, one worker and
one intra-op thread, process pinned to CPU 2. Sentence splitting is set to
`NONE`; the input is one already-segmented sentence.

| Observation | Base | Patch |
| --- | --- | --- |
| Translation completes while index is still downloading | No | Yes |
| Translation wall time | 2.052053 seconds | 0.043510 seconds |
| Incremental index chunks before controller releases the response | 99 | 3 |
| Final index packages | 100 | 100 |
| Final index SHA-256 matches | Yes | Yes |
| Translation matches the independent foreground call | Yes | Yes |

Both return `Esta aplicación traduce texto en español.` for
`This application translates text into Spanish.`

The two-second delay is a deliberately controlled observation window. These are
responsiveness measurements for this scenario, not a claim about general model
throughput, other hardware, or public-server latency. The HTTP response keeps
making progress, so an inactivity timeout would not address this contention.
The patch neither changes inference nor adjusts timeouts or retry behavior.

Raw JSON and stdout logs are included. The host emitted an optional UCX VFS
socket warning; it did not stop inference, HTTP verification, or the tests.

## Model-free regression tests

Four new parameterized cases cover cold/warm graph lookup during a refresh,
serialization of simultaneous refreshes, and lock release after all four
download attempts fail. The unchanged baseline has **2 failures and 2 passes**;
both failures are the public translation calls blocked by the original lock.

The complete four-file offline CI selection passes **89 tests**. Both the
workflow's `ARGOS_CHUNK_TYPE=ARGOSTRANSLATE` and the developer guide's `NONE`
configuration were checked. The observed environment was Python 3.12; CI's
configured Python 3.11 was not independently installed for this run.

```sh
ARGOS_CHUNK_TYPE=ARGOSTRANSLATE python run_source_tests.py /path/to/fixed /path/to/fixed --disable-socket -q tests/test_package.py tests/test_tokenizer.py tests/test_translate.py tests/test_cache_concurrency.py
ARGOS_CHUNK_TYPE=ARGOSTRANSLATE python run_source_tests.py /path/to/base /path/to/fixed --disable-socket -q tests/test_cache_concurrency.py -k index_refresh
```

Set isolated XDG/Argos directories as usual before these commands. The driver
imports and asserts the requested source path before pytest collects the test
checkout, preventing test-package collection from replacing the intended base
implementation. Both recorded final invocations used this driver.

Black passes for all 16 source/setup files, and `git diff --check` passes. Mypy
retains the same five baseline errors; only the package.py diagnostic line
number advances by the three inserted lock-declaration lines. Isort retains
the same three baseline files. Raw logs and the explicit normalization are
included. No all-gates-green claim is made.
