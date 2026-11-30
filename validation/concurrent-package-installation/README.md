# Concurrent package installation evidence

Source: [`a715f64f202a464abdc31e07945ce75d9aeb7c0a`](https://github.com/Afloat16/argos-translate/commit/a715f64f202a464abdc31e07945ce75d9aeb7c0a). Baseline: upstream `5d65831325b9a7971431e532d2e8c98e0c577090`.

## Observed behavior

Two separate `AvailablePackage` objects installing the same completed download race with archive cleanup. The existing global package lock serializes extraction, but a caller can delete the archive before another caller opens it. In four runs using the original 66,585,033-byte French-to-English model archive, baseline produced one successful and one failed installation per run. The fixed version completed all eight calls.

The probe uses only a simultaneous-start barrier; it does not replace the installer, ZIP operations, package lock or unlink. `networking.get_from` replays the exact original archive bytes for offline verification. After installation, every regular file was checked against the original ZIP entry's CRC and size: 8 files totaling 82,556,925 bytes. Real CTranslate2 inference using the installed weights and SentencePiece tokenizer returned the same French-to-English result on both versions.

The shared-lock diagnostic confirms one live lock for an identical path, a strong reference throughout its context and collection after release, leaving zero registry entries. The model-file lock does not replace the package graph lock. Separate regression cases verify progress for a different model or version during a blocked download, available local package reads, and retries after download or installation errors.

## Run

Prepare Python 3.12 with the repository dependencies, CTranslate2 4.9.1, SentencePiece 0.2.3, pytest and pytest-socket. The recorded environment also had optional spaCy 3.8.18 and Stanza 1.10.1. Download the [original public archive](https://data.argosopentech.com/argospm/v1/translate-fr_en-1_9.argosmodel) separately and verify SHA256 `3b3052fee6bb1e8e8e632a26a723eb2a2c7710dfe73ba61ffd9b83e85d4f14c1`.

```sh
python run_without_network.py verify_argos_install_concurrency.py   /absolute/path/to/source-checkout   /absolute/path/to/translate-fr_en-1_9.argosmodel   /absolute/path/to/output
```

Run that command once against baseline and once against the fixed source. The recorded final runs used CPU 2 with `taskset`; this is not a timing benchmark. The verifier creates and removes its own `output/runtime` directory, so choose a fresh output location. `result.json` and raw log files are retained here.

The Linux/libseccomp wrapper applies `NO_NEW_PRIVS` and a thread-synchronized syscall filter only to its process and descendants. It blocks network operations and aborts if self-checks fail. It does not request elevated privileges or modify host networking. Model execution and tests were completed under this restriction. Some dependency startup logs report denied local sockets; these did not prevent the recorded checks from completing.

For the four explicit offline CI modules, use isolated XDG directories and the source-verifying pytest wrapper:

```sh
ARGOS_CHUNK_TYPE=ARGOSTRANSLATE XDG_DATA_HOME=/absolute/path/to/test-data XDG_CONFIG_HOME=/absolute/path/to/test-config XDG_CACHE_HOME=/absolute/path/to/test-cache python run_without_network.py run_argos_source_tests.py   /absolute/path/to/source-checkout /absolute/path/to/test-checkout   --disable-socket -q tests/test_package.py tests/test_tokenizer.py   tests/test_translate.py tests/test_cache_concurrency.py
```

Fixed source: **90 passed**. The five new cases against verified baseline source: **1 failed, 4 passed**. The new cases are in the existing CI-listed concurrency module.

## Gates and scope

Black passes for 16 source/setup files, scoped isort with the Black profile passes for the two changed files, and `git diff --check` passes. Default mypy has the same five pre-existing errors; the `package.py` default-argument diagnostic moves from line 349 to line 368. Default isort reports the same three source files on baseline and fixed. Complete diagnostics and normalization details are included.

This change synchronizes `AvailablePackage.install()` callers in one process. It does not coordinate independent processes or extend a standalone `download()` path's lifetime. Successful archive cleanup remains: a waiting installer downloads again after the earlier installer removes the cache entry. No translation-throughput claim is made. Python 3.11 CI and other operating systems were not executed locally.

The proposed fix is independent of atomic download publication (#563) and failed package-update rollback (#561), neither of which changes this installation lifecycle.
