"""Offline CLI checks. The child runner writes synthetic evidence only."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.parsers.yaml_loader import BACKEND_DIR, yaml_loader
from app.schemas.contract import Contract
from app.schemas.result import ValidationResult

EXAMPLES = BACKEND_DIR / "contracts/v1/examples"
FAKE = [sys.executable, str(Path(__file__).with_name("fake_runner.py"))]


@pytest.fixture
def runs():
    with TemporaryDirectory() as temp:
        yield Path(temp) / "run reports"


def validate(runs, *options, case="ok"):
    argv = [
        sys.executable,
        "-B",
        "-m",
        "app.cli",
        "validate",
        "--runs-dir",
        str(runs),
        "--run-id",
        "offline",
        *options,
    ]
    if case:
        argv.extend(["--runner", *FAKE, case])
    return subprocess.run(
        argv, cwd=BACKEND_DIR, capture_output=True, text=True, timeout=15, check=False
    )


def read_report(runs, process, fixture="S1"):
    path = runs / "offline" / "validation-result.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == json.loads(process.stdout)
    report = ValidationResult.model_validate(data)
    report.check_contract(Contract.model_validate(yaml_loader(fixture)))
    assert report.exit_code == process.returncode
    assert report.selected == ["T1", "T2", "T3", "T4", "T5", "T6"]
    return report


def test_baseline_uses_s1_inputs_and_runs_every_probe(runs):
    inputs = yaml_loader("S1")
    inputs["candidate"] = inputs["baseline"]
    assert yaml_loader("Baseline") == inputs
    process = validate(runs, "--dir", str(EXAMPLES / "Baseline"))
    assert process.returncode == 0, process.stderr
    report = read_report(runs, process, "Baseline")
    assert report.gate == "PASS"
    assert report.diff == report.impact == []
    assert all(row.status == "PASS" for row in report.results)


def test_completed_s1_runner_yields_gate_failure_and_explanation(runs):
    process = validate(runs, "--mode", "auto")
    assert process.returncode == 1, process.stderr
    report = read_report(runs, process)
    assert report.gate == "FAIL"
    assert report.mode == "full"
    assert report.diff[0]["id"] == "F3"
    assert report.impact[-1]["path"] == ["F3", "T3", "postgres", "orders", "http"]
    assert "DB -> API -> WEB" in process.stderr
    assert [row.id for row in report.results if row.status == "FAIL"] == ["T3"]
    assert (runs / "offline/response.json").is_file()
    assert not (runs / "offline/error.json").exists()


@pytest.mark.parametrize("case", [None, "wrong-id", "reset-failed", "nonzero"])
def test_infrastructure_error_overrides_any_measurements(runs, case):
    process = validate(runs, case=case)
    assert process.returncode == 2, process.stderr
    report = read_report(runs, process)
    assert report.gate == "ERROR"
    assert all(
        row.status == "ERROR" and row.ms is None and row.actual is None
        for row in report.results
    )
    assert (runs / "offline/error.json").is_file()
    assert not (runs / "offline/response.json").exists()


def test_diagnostic_reports_only_t3_and_never_writes_a_gate(runs):
    process = validate(runs, "--mode", "diagnostic")
    assert process.returncode == 1, process.stderr
    reply = json.loads(process.stdout)
    assert [row["id"] for row in reply["results"]] == ["T3"]
    assert "gate" not in reply
    assert not (runs / "offline/validation-result.json").exists()


def test_invalid_contract_is_reported_before_runner_start(runs):
    process = validate(runs, "--dir", str(EXAMPLES / "invalid"))
    assert process.returncode == 2
    error = json.loads((runs / "offline/error.json").read_text(encoding="utf-8"))
    assert error["field"] == "input"
    assert "Missing required" in error["message"]
    assert not (runs / "offline/request.json").exists()


def test_reused_run_id_cannot_replace_a_previous_report(runs):
    assert validate(runs).returncode == 1
    path = runs / "offline/validation-result.json"
    original = path.read_bytes()
    duplicate = validate(runs, "--dir", str(EXAMPLES / "Baseline"))
    assert duplicate.returncode == 2
    assert "already exists" in duplicate.stderr
    assert path.read_bytes() == original
    assert not (runs / "offline/error.json").exists()
