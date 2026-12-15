"""Locate the real Network runner for offline Developer integration tests."""

import io
import os
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.parsers.yaml_loader import BACKEND_DIR


@pytest.fixture(scope="session")
def n03_lab():
    """Optionally test against a trusted local revision without switching branches."""
    root = BACKEND_DIR.parent
    ref = os.environ.get("NETLINT_TEST_N03_REF")
    if not ref:
        if not (root / "lab/runner.py").is_file():
            pytest.skip(
                "N03 absent, set NETLINT_TEST_N03_REF to a trusted local revision"
            )
        yield root / "lab"
        return

    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"],
        cwd=root,
        text=True,
    ).strip()
    archive = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=tar",
            commit,
            "lab",
            "backend/contracts/v1/examples/S1",
        ],
        cwd=root,
    )
    with TemporaryDirectory() as temp:
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(temp, filter="data")
        lab = Path(temp) / "lab"
        if not (lab / "runner.py").is_file():
            pytest.fail(f"Missing lab/runner.py in {commit}")
        yield lab
