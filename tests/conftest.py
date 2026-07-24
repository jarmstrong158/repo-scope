"""Put the repo root on sys.path so the flat modules (methodology, lib, ...)
import the same way the scripts do when run as `python estimate.py`."""

import os
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)


@pytest.fixture
def repo_root_file():
    """Read a file from the repo root as text, so tests can assert the
    human-readable docs still mirror the frozen code constants."""

    def _read(name: str) -> str:
        with open(os.path.join(REPO_ROOT, name), encoding="utf-8") as fh:
            return fh.read()

    return _read
