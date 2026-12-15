"""Exercise the real process boundary using a synthetic runner and isolated files."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.integrations import execution
from app.integrations.execution import (
    RunnerExecutionError,
    execute_runner,
    write_json_atomic,
)
from app.integrations.runner import RunnerError, RunnerFixture
from app.parsers.yaml_loader import BACKEND_DIR

FAKE = [sys.executable, str(Path(__file__).with_name("fake_runner.py"))]


@pytest.fixture
def lab():
    return RunnerFixture.load(BACKEND_DIR / "contracts/v1/examples/S1", sha="a" * 40)


@pytest.fixture
def diagnostic(lab):
    return lab.build_manifest(mode="diagnostic", selected=["T3"])


@pytest.fixture
def runs():
    with TemporaryDirectory() as temp:
        directory = Path(temp) / "runs with spaces"
        directory.mkdir()
        yield directory


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_completed_diagnostic_keeps_measured_fail_separate_from_gate(
    lab, diagnostic, runs
):
    reply = execute_runner(lab, diagnostic, command=[*FAKE, "ok"], runs_dir=runs)
    directory = runs / diagnostic.run_id
    assert read_json(directory / "request.json") == diagnostic.model_dump()
    assert read_json(directory / "response.json") == reply.model_dump()
    assert read_json(directory / "stdout.log") == reply.model_dump()
    assert "synthetic runner" in (directory / "stderr.log").read_text(encoding="utf-8")
    assert reply.results[0].status == "FAIL"
    assert (directory / reply.reset.evidence).is_file()
    assert not (directory / "error.json").exists()
    assert not (directory / "validation-result.json").exists()


def test_full_run_returns_all_measurements_and_rejects_reuse(lab, runs):
    manifest = lab.build_manifest()
    reply = execute_runner(lab, manifest, command=[*FAKE, "ok"], runs_dir=runs)
    assert [row.id for row in reply.results] == manifest.selected
    with pytest.raises(RunnerError, match="already exists"):
        execute_runner(lab, manifest, command=[*FAKE, "nonzero"], runs_dir=runs)
    directory = runs / manifest.run_id
    assert read_json(directory / "response.json") == reply.model_dump()
    assert not (directory / "error.json").exists()


@pytest.mark.parametrize(
    "case, reason",
    [
        ("nonzero", "exited with code 2"),
        ("invalid-json", "Invalid JSON"),
        ("invalid-utf8", "decode"),
        ("wrong-id", "run_id"),
        ("reset-failed", "baseline reset"),
        ("missing-log", "T3: missing"),
        ("empty-reset", "reset: missing"),
        ("outside", "invalid evidence path"),
        ("self-reference", "invalid evidence path"),
        ("listener_ready", "insufficient evidence"),
        ("route_ok", "insufficient evidence"),
        ("drop_delta", "insufficient evidence"),
        ("no-drops", "insufficient evidence"),
    ],
)
def test_rejected_run_preserves_raw_logs_and_error(lab, diagnostic, runs, case, reason):
    (runs / "outside.log").write_text("unrelated", encoding="utf-8")
    with pytest.raises(RunnerExecutionError, match=reason):
        execute_runner(lab, diagnostic, command=[*FAKE, case], runs_dir=runs)
    directory = runs / diagnostic.run_id
    error = read_json(directory / "error.json")
    assert reason in error["error"]
    assert error["returncode"] == (2 if case == "nonzero" else 0)
    assert (directory / "stdout.log").stat().st_size
    assert (directory / "stderr.log").stat().st_size
    assert not (directory / "response.json").exists()


def test_missing_executable_records_infrastructure_error(lab, diagnostic, runs):
    with pytest.raises(RunnerError):
        execute_runner(lab, diagnostic, command=[str(runs / "missing")], runs_dir=runs)
    error = read_json(runs / diagnostic.run_id / "error.json")
    assert error["returncode"] is None
    assert error["run_id"] == diagnostic.run_id


def test_timeout_cannot_confirm_reset(lab, diagnostic, runs, monkeypatch):
    assert execution.RUN_TIMEOUT_SECONDS == 90
    monkeypatch.setattr(execution, "RUN_TIMEOUT_SECONDS", 1)
    with pytest.raises(RunnerError, match="timed out"):
        execute_runner(lab, diagnostic, command=[*FAKE, "timeout"], runs_dir=runs)
    directory = runs / diagnostic.run_id
    assert "reset unverified" in read_json(directory / "error.json")["error"]
    assert not (directory / "response.json").exists()


def test_mutated_manifest_rejected_before_writing_files(lab, diagnostic, runs):
    diagnostic.run_id = "../invalid"
    with pytest.raises(RunnerError, match="run_id"):
        execute_runner(lab, diagnostic, command=[*FAKE, "ok"], runs_dir=runs)
    assert not list(runs.iterdir())


def test_failed_atomic_publish_leaves_original_intact(runs, monkeypatch):
    destination = runs / "report.json"
    write_json_atomic(destination, {"old": True})

    def interrupt(source, target):
        assert source.parent == target.parent
        assert read_json(source) == {"new": True}
        raise OSError("interrupted")

    monkeypatch.setattr(Path, "replace", interrupt)
    with pytest.raises(OSError, match="interrupted"):
        write_json_atomic(destination, {"new": True})
    assert read_json(destination) == {"old": True}
    assert list(runs.iterdir()) == [destination]
