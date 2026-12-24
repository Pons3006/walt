"""The library and the tests type-check with pyright, using the settings in pyproject.toml."""

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("pyright", reason="install the dev extra to run pyright")
ROOT = Path(__file__).resolve().parents[2]


def test_pyright_finds_no_errors():
    result = subprocess.run([sys.executable, "-m", "pyright", "--pythonpath", sys.executable],
                            cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout[-4000:]
