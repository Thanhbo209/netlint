"""Synthetic N03 stage logs for offline recovery checks."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.cli import main
from app.integrations.network_adapter import (
    parse_network_response,
    verify_network_recovery,
)
from app.integrations.runner import RunnerError, RunnerFixture
from app.parsers.yaml_loader import BACKEND_DIR


def measurement(contract, tid, *, blocked=False):
    flow = contract.policies.flows[contract.test_cases.tests[tid].policy]
    nodes = contract.topology.nodes
    denied = blocked or flow.expect == "DENY"
    return {
        "id": tid,
        "expected": flow.expect,
        "actual": "DENY" if denied else "ALLOW",
        "status": "FAIL" if blocked else "PASS",
        "ms": 1501.73 if denied else 0.2,
        "evidence": {
            "src": str(next(iter(nodes[flow.src].values()))),
            "sport": 45231,
            "dst": str(next(iter(nodes[flow.dst].values()))),
            "port": flow.port,
            "listener": "ready",
            "tcp": "timeout" if denied else "connected",
            "fw": "drop" if denied else "accept",
            "packets_before": 0,
            "packets_after": 2,
        },
    }


def exchange(name="S1", diagnostic=False):
    fixture = RunnerFixture.load(
        BACKEND_DIR / "contracts/v1/examples" / name, sha="a" * 40
    )
    contract = fixture.contract
    request = fixture.build_manifest(
        mode="diagnostic" if diagnostic else "full",
        selected=["T3"] if diagnostic else None,
        run_id="recovery-test",
    )
    baseline = [measurement(contract, tid) for tid in contract.test_cases.tests]
    rows = [
        measurement(contract, tid, blocked=name == "S1" and tid == "T3")
        for tid in request.selected
    ]
    stdout = json.dumps(
        {
            "version": "1.0",
            "run_id": request.run_id,
            "revision": request.revision,
            "results": rows,
        }
    )
    reply = parse_network_response(fixture, request, stdout)
    lines = ["fw applied b1", *["baseline " + json.dumps(row) for row in baseline]]
    if name == "S1":
        lines.extend("candidate " + json.dumps(row) for row in rows)
        lines.append("route api -> db via fw")
        lines.extend("reset " + json.dumps(row) for row in baseline)
    return contract, reply, lines


@pytest.mark.parametrize(
    "name, diagnostic, stage",
    [("Baseline", False, "baseline"), ("S1", False, "reset"), ("S1", True, "reset")],
)
def test_final_baseline_requires_all_six_even_for_diagnostics(name, diagnostic, stage):
    contract, reply, lines = exchange(name, diagnostic)
    recovery = verify_network_recovery(contract, reply, "\r\n".join(lines))
    assert recovery.stage == stage
    assert [row.id for row in recovery.results] == list(contract.test_cases.tests)
    assert all(row.status == "PASS" for row in recovery.results)
    if name == "S1":
        assert next(row for row in reply.results if row.id == "T3").actual == "DENY"
        assert recovery.results[2].actual == "ALLOW"


@pytest.mark.parametrize(
    "change, reason",
    [
        (lambda lines: lines.clear(), "missing baseline T1"),
        (lambda lines: lines.pop(1), "expected baseline T1"),
        (lambda lines: lines.pop(7), "expected candidate T3"),
        (lambda lines: lines.pop(), "missing reset T6"),
        (lambda lines: lines.pop(-4), "expected reset T3"),
        (lambda lines: lines.insert(-1, lines[-2]), "expected reset T6"),
        (lambda lines: lines.append(lines[-1]), "extra reset"),
        (lambda lines: lines.insert(1, lines[-1]), "expected baseline T1"),
        (lambda lines: lines.append("reset"), "missing measurement"),
        (lambda lines: lines.append("reset {"), "Invalid JSON"),
        (lambda lines: lines.append('reset {"id":"T3","id":"T3"}'), "Duplicate JSON"),
        (lambda lines: lines.append("reset []"), "top-level JSON object"),
    ],
)
def test_incomplete_or_ambiguous_log_cannot_verify_recovery(change, reason):
    contract, reply, lines = exchange(diagnostic=True)
    change(lines)
    with pytest.raises(RunnerError, match=reason):
        verify_network_recovery(contract, reply, "\n".join(lines))


@pytest.mark.parametrize("stage", ["baseline", "reset"])
def test_confirmed_t3_failure_outside_candidate_blocks_the_run(stage):
    contract, reply, lines = exchange()
    index = next(
        i for i, line in enumerate(lines) if line.startswith(stage + ' {"id": "T3"')
    )
    lines[index] = stage + " " + json.dumps(measurement(contract, "T3", blocked=True))
    with pytest.raises(RunnerError, match=f"{stage}: T3 failed"):
        verify_network_recovery(contract, reply, "\n".join(lines))


@pytest.mark.parametrize("name, stage", [("Baseline", "baseline"), ("S1", "candidate")])
def test_log_must_match_the_measurement_returned_on_stdout(name, stage):
    contract, reply, lines = exchange(name)
    index = next(i for i, line in enumerate(lines) if line.startswith(stage + " "))
    lines[index] = lines[index].replace("45231", "45232")
    with pytest.raises(RunnerError, match="differs from stdout"):
        verify_network_recovery(contract, reply, "\n".join(lines))


def test_bad_reset_evidence_overrides_candidate_failure_and_preserves_logs(capsys):
    _, reply, lines = exchange()
    lines[-1] = lines[-1].replace('"packets_after": 2', '"packets_after": 0')
    with TemporaryDirectory() as root:
        # Feed a completed subprocess exchange to the CLI without invoking the lab.
        path = Path(root) / "stage.log"
        path.write_text("\n".join(lines), encoding="utf-8")
        code = main(
            [
                "validate",
                "--run-id",
                reply.run_id,
                "--runs-dir",
                root,
                "--runner-protocol",
                "n03",
                "--runner",
                sys.executable,
                "-c",
                "import sys, pathlib; print(sys.argv[1]); print(pathlib.Path(sys.argv[2]).read_text(), file=sys.stderr)",
                reply.model_dump_json(),
                str(path),
            ]
        )
        report = json.loads(capsys.readouterr().out)
        assert code == report["exit_code"] == 2
        assert report["gate"] == "ERROR"
        assert "reset: T6: firewall packet counter" in report["reason"]
        directory = Path(root) / reply.run_id
        assert (directory / "network-response.json").is_file()
        assert (directory / "stderr.log").is_file()
        assert (directory / "error.json").is_file()
        assert not (directory / "recovery.json").exists()
        assert not (directory / "response.json").exists()
