"""Test fixtures.

The workbooks are built once per test session rather than committed, so the test
data cannot drift away from the generator that documents what each file is for.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))

from tvalidate.config import load_config  # noqa: E402


@pytest.fixture(scope="session")
def config():
    return load_config(REPO / "config")


@pytest.fixture(scope="session")
def fixtures(tmp_path_factory) -> Path:
    """Build the fixture workbooks into a temporary directory."""
    import make_fixtures

    out = tmp_path_factory.mktemp("fixtures")
    make_fixtures.build_all(out)
    return out


@pytest.fixture(scope="session")
def results(fixtures, config):
    """Process every fixture once; keyed by file name."""
    from tvalidate.cli import process_file

    return {p.name: process_file(p, config) for p in sorted(fixtures.glob("*.xlsx"))}
