"""Run a checkout's test files against an explicitly imported source checkout."""

import os
from pathlib import Path
import sys

source = Path(sys.argv[1]).resolve()
test_checkout = Path(sys.argv[2]).resolve()
sys.path.insert(0, str(source))

from argostranslate import package, translate
import pytest

assert Path(package.__file__).resolve().parent.parent == source
assert Path(translate.__file__).resolve().parent.parent == source
os.chdir(test_checkout)
print(f"Verified source: {package.__file__}", flush=True)
raise SystemExit(pytest.main(sys.argv[3:]))
