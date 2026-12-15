import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from pydantic import ValidationError

from app.integrations.runner import RunnerError, RunnerFixture
from app.parsers.yaml_loader import BACKEND_DIR, REQUIRED_FILES
from app.schemas.result import ValidationResult

V1 = BACKEND_DIR / "contracts/v1"
S1 = V1 / "examples/S1"
EXAMPLES = V1 / "runner"


@pytest.fixture
def lab():
    request = json.loads(
        (EXAMPLES / "request.example.json").read_text(encoding="utf-8")
    )
    return RunnerFixture.load(S1, sha=request["sha"])


@pytest.fixture
def diagnostic(lab):
    return lab.build_manifest(
        mode="diagnostic", selected=["T3"], run_id="example-s1-t3"
    )


@pytest.fixture
def response():
    return json.loads((EXAMPLES / "response.example.json").read_text(encoding="utf-8"))


def test_example_exchange_allows_measured_failure_without_a_gate(lab, diagnostic):
    request = lab.parse_manifest(
        (EXAMPLES / "request.example.json").read_text(encoding="utf-8")
    )
    assert request == diagnostic
    stdout = (EXAMPLES / "response.example.json").read_text(encoding="utf-8")
    reply = lab.parse_response(request, returncode=0, stdout=stdout)
    assert reply.results[0].status == "FAIL"
    assert reply.reset.verified
    with pytest.raises(ValidationError):
        ValidationResult.model_validate(reply.model_dump())


def test_full_manifest_defaults_to_the_entire_catalog(lab):
    first = lab.build_manifest()
    assert first.run_id != lab.build_manifest().run_id
    assert first.selected == ["T1", "T2", "T3", "T4", "T5", "T6"]
    assert first.timeout_ms == 1500
    assert first.fixture_sha256.keys() == REQUIRED_FILES
    assert lab.parse_manifest(first.model_dump_json()) == first


def test_relative_fixture_directory_from_backend(monkeypatch, lab, diagnostic):
    monkeypatch.chdir(BACKEND_DIR)
    runner = RunnerFixture.load(Path("contracts/v1/examples/S1"), sha=lab.sha)
    assert runner.parse_manifest(diagnostic.model_dump_json()) == diagnostic


@pytest.mark.parametrize(
    "mode, selected, message",
    [
        ("full", ["T3"], "required"),
        ("selective", ["T3"], "required"),
        ("selective", ["T1", "T4", "T5"], "T6"),
        ("diagnostic", ["T1"], "T3"),
        ("diagnostic", ["T3", "T3"], "duplicate"),
        ("diagnostic", ["T99"], "unknown"),
        ("diagnostic", [], "selected"),
    ],
)
def test_selection_rules(lab, mode, selected, message):
    with pytest.raises(ValueError, match=message):
        lab.build_manifest(mode=mode, selected=selected)


@pytest.mark.parametrize(
    "field, value",
    [
        ("version", "2.0"),
        ("run_id", "../escape"),
        ("fixture", "S2"),
        ("revision", "c2"),
        ("timeout_ms", "1500"),
        ("timeout_ms", 0),
        ("timeout_ms", 1501),
        ("timeout_ms", 500),
        ("sha", "deadbeef"),
        ("sha", "a" * 40),
        ("fixture_sha256", {}),
        ("extra", True),
    ],
)
def test_runner_rejects_invalid_manifest(lab, diagnostic, field, value):
    data = diagnostic.model_dump()
    data[field] = value
    with pytest.raises(RunnerError, match=field):
        lab.parse_manifest(json.dumps(data))


def test_hashes_match_across_checkouts_but_detect_fixture_changes(lab, diagnostic):
    with TemporaryDirectory() as temp:
        copy = shutil.copytree(S1, Path(temp) / "S1")
        yaml = copy / "candidate.yaml"
        text = yaml.read_text(encoding="utf-8")
        for newline in ("\r\n", "\n"):
            yaml.write_text(text, encoding="utf-8", newline=newline)
            runner = RunnerFixture.load(copy, sha=lab.sha)
            assert runner.parse_manifest(diagnostic.model_dump_json()) == diagnostic

        yaml.write_text(text + "\n# Changed after request creation\n", encoding="utf-8")
        runner = RunnerFixture.load(copy, sha=lab.sha)
        with pytest.raises(RunnerError, match="fixture_sha256"):
            runner.parse_manifest(diagnostic.model_dump_json())


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda r: r.update(version="2.0"), "version"),
        (lambda r: r.update(run_id="other"), "run_id"),
        (lambda r: r.update(fixture="S2"), "fixture"),
        (lambda r: r.update(revision="c2"), "revision"),
        (lambda r: r.update(sha="b" * 40), "sha"),
        (
            lambda r: r["fixture_sha256"].update({"policies.yaml": "0" * 64}),
            "fixture_sha256",
        ),
        (lambda r: r["results"].clear(), "results"),
        (lambda r: r["results"].append(r["results"][0]), "duplicate"),
        (lambda r: r["results"][0].update(id="T4"), "T4"),
        (lambda r: r["results"][0].update(expected="DENY", status="PASS"), "P3"),
        (lambda r: r["results"][0].update(status="PASS"), "contradicts"),
        (lambda r: r["results"][0].update(evidence=" "), "evidence"),
        (lambda r: r["results"][0].update(status="ERROR"), "completed"),
        (
            lambda r: r["results"][0].update(status="SKIPPED", actual=None, ms=None),
            "completed",
        ),
        (lambda r: r.pop("reset"), "reset"),
        (lambda r: r["reset"].update(verified=False), "reset"),
        (lambda r: r["reset"].update(verified="true"), "verified"),
        (lambda r: r["reset"].update(evidence=" "), "evidence"),
        (lambda r: r.update(gate="PASS"), "gate"),
    ],
)
def test_cli_rejects_untrusted_response(lab, diagnostic, response, change, message):
    change(response)
    with pytest.raises(RunnerError, match=message):
        lab.parse_response(diagnostic, returncode=0, stdout=json.dumps(response))


@pytest.mark.parametrize("returncode", [2, 1, -1])
def test_process_error_overrides_valid_json(lab, diagnostic, response, returncode):
    with pytest.raises(RunnerError, match="exited"):
        lab.parse_response(
            diagnostic, returncode=returncode, stdout=json.dumps(response)
        )


@pytest.mark.parametrize(
    "stdout", ["", "log\n{}", "{}{}", "[]", '{"id":1,"id":2}', '{"ms":NaN}']
)
def test_stdout_requires_one_unambiguous_object(lab, diagnostic, stdout):
    with pytest.raises(RunnerError):
        lab.parse_response(diagnostic, returncode=0, stdout=stdout)


def test_selective_runner_returns_exactly_selected_measurements_in_any_order(
    lab, response
):
    request = lab.build_manifest(
        run_id=response["run_id"], mode="selective", selected=["T1", "T4", "T5", "T6"]
    )
    response["results"] = []
    for key in reversed(request.selected):
        expected = "ALLOW" if key == "T1" else "DENY"
        response["results"].append(
            {
                "id": key,
                "expected": expected,
                "actual": expected,
                "status": "PASS",
                "ms": 10,
                "evidence": f"example/{key}.log",
            }
        )
    reply = lab.parse_response(request, returncode=0, stdout=json.dumps(response))
    assert [row.id for row in reply.results] == list(reversed(request.selected))
    response["results"].pop()
    with pytest.raises(RunnerError, match="T1"):
        lab.parse_response(request, returncode=0, stdout=json.dumps(response))
