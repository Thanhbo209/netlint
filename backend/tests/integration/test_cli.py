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


def test_n03_passes_one_json_argument_and_preserves_the_local_request(runs):
    # A child process echoes its arguments, then fails before measuring.
    process = validate(
        runs,
        "--runner-protocol",
        "n03",
        "--runner",
        sys.executable,
        "-c",
        "import json, sys; print(json.dumps(sys.argv[1:])); sys.exit(2)",
        case=None,
    )
    assert process.returncode == 2
    directory = runs / "offline"
    (argument,) = json.loads((directory / "stdout.log").read_text(encoding="utf-8"))
    wire = json.loads(argument)
    local = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    assert wire == json.loads(
        (directory / "network-request.json").read_text(encoding="utf-8")
    )
    assert wire["sha256"] == local["fixture_sha256"]["candidate.yaml"]
    assert wire["run_id"] == local["run_id"] == "offline"
    assert local["sha"] and "sha" not in wire
    assert read_report(runs, process).gate == "ERROR"
    assert not (directory / "network-response.json").exists()


def test_n03_stale_counter_preserves_raw_log_but_rejects_reply(runs):
    reply = {
        "version": "1.0",
        "run_id": "offline",
        "revision": "c1",
        "results": [
            {
                "id": "T3",
                "expected": "ALLOW",
                "actual": "DENY",
                "status": "FAIL",
                "ms": 1501.73,
                "evidence": {
                    "src": "10.42.20.10",
                    "sport": 45231,
                    "dst": "10.42.30.10",
                    "port": 5432,
                    "listener": "ready",
                    "tcp": "timeout",
                    "fw": "drop",
                    "packets_before": 8,
                    "packets_after": 8,
                },
            }
        ],
    }
    process = validate(
        runs,
        "--mode",
        "diagnostic",
        "--runner-protocol",
        "n03",
        "--runner",
        sys.executable,
        "-c",
        "import sys; print(sys.argv[1])",
        json.dumps(reply),
        case=None,
    )
    assert process.returncode == 2
    directory = runs / "offline"
    error = json.loads((directory / "error.json").read_text(encoding="utf-8"))
    assert error["returncode"] == 0
    assert "T3: firewall packet counter did not increase" in error["message"]
    assert json.loads((directory / "stdout.log").read_text(encoding="utf-8")) == reply
    assert not (directory / "network-response.json").exists()
    assert not (directory / "response.json").exists()


@pytest.mark.skipif(
    not (BACKEND_DIR.parent / "lab/runner.py").is_file(),
    reason="N03 runner absent from this checkout",
)
@pytest.mark.parametrize(
    "fixture, mode, count",
    [("Baseline", "full", 6), ("S1", "full", 6), ("S1", "diagnostic", 1)],
)
def test_cli_invokes_n03_main_without_opening_the_lab(runs, fixture, mode, count):
    # Run N03's actual stage sequence, stdout writer and stderr logger using
    # simulated TCP outcomes and a mock lab in this isolated child.
    offline = """
import contextlib, json, sys
from unittest.mock import Mock, call, patch
sys.path.insert(0, sys.argv.pop(1))
import runner

real_probe = runner.probe
def probe(lab, tid):
    blocked = tid in ("T4", "T5", "T6") or (lab.apply.call_args == call("c1") and tid == "T3")
    action = "drop" if blocked else "accept"
    lab.counter.side_effect = [(2, action), (4, action)]
    outcome, ms = ("timeout", 1501.73) if blocked else ("connected", 0.2)
    lab.run.return_value = json.dumps([outcome, ms, 45231])
    return real_probe(lab, tid)

lab = Mock(docs=runner.fixture())
with patch.object(runner, "open_lab", return_value=contextlib.nullcontext(lab)), \\
     patch.object(runner, "probe", probe):
    sys.exit(runner.main(sys.argv[1:]))
"""
    process = validate(
        runs,
        "--dir",
        str(EXAMPLES / fixture),
        "--mode",
        mode,
        "--runner-protocol",
        "n03",
        "--runner",
        sys.executable,
        "-B",
        "-c",
        offline,
        str(BACKEND_DIR.parent / "lab"),
        case=None,
    )
    directory = runs / "offline"
    assert process.returncode == (1 if fixture == "S1" else 0), process.stderr
    assert not (directory / "error.json").exists()
    reply = json.loads(
        (directory / "network-response.json").read_text(encoding="utf-8")
    )
    assert reply["run_id"] == "offline"
    assert len(reply["results"]) == count
    assert [row["id"] for row in reply["results"] if row["status"] == "FAIL"] == (
        ["T3"] if fixture == "S1" else []
    )
    assert "sha" not in reply and "reset" not in reply
    verified = json.loads((directory / "response.json").read_text(encoding="utf-8"))
    assert verified["reset"] == {"verified": True, "evidence": "recovery.json"}
    assert verified["results"] == reply["results"]
    recovery = json.loads((directory / "recovery.json").read_text(encoding="utf-8"))
    assert recovery["stage"] == ("reset" if fixture == "S1" else "baseline")
    assert recovery["run_id"] == reply["run_id"]
    assert len(recovery["results"]) == 6
    assert all(row["status"] == "PASS" for row in recovery["results"])
    assert recovery["results"][2]["actual"] == "ALLOW"
    if mode == "full":
        assert read_report(runs, process, fixture).gate == (
            "FAIL" if fixture == "S1" else "PASS"
        )
    else:
        assert json.loads(process.stdout) == verified
        assert not (directory / "validation-result.json").exists()
