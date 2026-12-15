"""Check the Developer adapter against N03 without running any lab operations."""

import importlib

import pytest

from app.integrations.network_adapter import build_network_manifest
from app.integrations.runner import RunnerFixture
from app.parsers.yaml_loader import BACKEND_DIR

LAB = BACKEND_DIR.parent / "lab"


@pytest.mark.skipif(
    not (LAB / "runner.py").is_file(), reason="N03 runner absent from this checkout"
)
@pytest.mark.parametrize(
    "name, mode, selected",
    [
        ("Baseline", "full", None),
        ("S1", "full", None),
        ("S1", "diagnostic", ["T3"]),
        ("S1", "selective", ["T6", "T1", "T5", "T4"]),
    ],
)
def test_n03_parser_accepts_developer_request(monkeypatch, name, mode, selected):
    monkeypatch.syspath_prepend(str(LAB))
    runner = importlib.import_module("runner")
    fixture = RunnerFixture.load(
        BACKEND_DIR / "contracts/v1/examples" / name, sha="a" * 40
    )
    request = fixture.build_manifest(mode=mode, selected=selected)

    argument = build_network_manifest(fixture, request)
    parsed = runner.parse_manifest(argument, runner.fixture())

    assert parsed["run_id"] == request.run_id
    assert parsed["selected"] == request.selected
    assert parsed["revision"] == request.revision
    assert parsed["sha256"] == fixture.hashes["candidate.yaml"]
