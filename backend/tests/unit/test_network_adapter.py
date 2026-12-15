import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.integrations.network_adapter import (
    build_network_manifest,
    parse_network_response,
)
from app.integrations.runner import RunnerError, RunnerFixture
from app.parsers.yaml_loader import BACKEND_DIR

EXAMPLES = BACKEND_DIR / "contracts/v1/examples"
SHA = "a" * 40


@pytest.mark.parametrize(
    "name, revision, snapshot",
    [("Baseline", "b1", "baseline.yaml"), ("S1", "c1", "candidate.yaml")],
)
def test_full_request_uses_the_s1_revision_digest(name, revision, snapshot):
    fixture = RunnerFixture.load(EXAMPLES / name, sha=SHA)
    s1 = RunnerFixture.load(EXAMPLES / "S1", sha=SHA)
    request = fixture.build_manifest(run_id="full-check")
    original = request.model_dump()

    argument = build_network_manifest(fixture, request)

    assert json.loads(argument) == {
        "version": "1.0",
        "run_id": "full-check",
        "fixture": "S1",
        "revision": revision,
        "selected": ["T1", "T2", "T3", "T4", "T5", "T6"],
        "timeout_ms": 1500,
        "sha256": s1.hashes[snapshot],
    }
    assert request.model_dump() == original


@pytest.mark.parametrize(
    "mode, selected",
    [("diagnostic", ["T3"]), ("selective", ["T6", "T1", "T5", "T4"])],
)
def test_selection_and_order_survive_translation(mode, selected):
    fixture = RunnerFixture.load(EXAMPLES / "S1", sha=SHA)
    request = fixture.build_manifest(mode=mode, selected=selected)
    payload = json.loads(build_network_manifest(fixture, request))
    assert payload["selected"] == selected
    assert payload["run_id"] == request.run_id
    assert request.mode == mode


@pytest.mark.parametrize(
    "field, value",
    [
        ("sha", "b" * 40),
        ("selected", ["T3"]),
        ("timeout_ms", 500),
        ("fixture", "Baseline"),
        ("fixture_sha256", {"baseline.yaml": "0" * 64}),
    ],
)
def test_revalidate_before_translation(field, value):
    fixture = RunnerFixture.load(EXAMPLES / "S1", sha=SHA)
    request = fixture.build_manifest().model_copy(update={field: value})
    with pytest.raises(RunnerError):
        build_network_manifest(fixture, request)


@pytest.mark.parametrize("name", ["S2", "Baseline"])
def test_never_relabel_a_candidate_as_another_fixture(name):
    with TemporaryDirectory() as temp:
        directory = shutil.copytree(EXAMPLES / "S1", Path(temp) / name)
        fixture = RunnerFixture.load(directory, sha=SHA)
        with pytest.raises(RunnerError, match="N03 supports only"):
            build_network_manifest(fixture, fixture.build_manifest())


@pytest.mark.parametrize(
    "name, filename", [("S1", "policies.yaml"), ("Baseline", "candidate.yaml")]
)
def test_matching_local_request_cannot_hide_drift_from_s1(name, filename):
    with TemporaryDirectory() as temp:
        directory = shutil.copytree(EXAMPLES / name, Path(temp) / name)
        with (directory / filename).open("a", encoding="utf-8") as stream:
            stream.write("\n# Different bytes from the runner's catalog\n")
        fixture = RunnerFixture.load(directory, sha=SHA)
        with pytest.raises(RunnerError, match="N03 S1 catalog"):
            build_network_manifest(fixture, fixture.build_manifest())


@pytest.fixture
def diagnostic_exchange():
    fixture = RunnerFixture.load(EXAMPLES / "S1", sha=SHA)
    request = fixture.build_manifest(mode="diagnostic", selected=["T3"])
    reply = {
        "version": "1.0",
        "run_id": request.run_id,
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
                    "packets_before": 4,
                    "packets_after": 6,
                },
            }
        ],
    }
    return fixture, request, reply


def test_network_reply_does_not_claim_local_identity_or_reset(diagnostic_exchange):
    fixture, request, reply = diagnostic_exchange
    parsed = parse_network_response(fixture, request, json.dumps(reply))
    assert parsed.model_dump() == reply


@pytest.mark.parametrize(
    "change, reason",
    [
        (lambda r: r.update(run_id="wrong"), "run_id"),
        (lambda r: r.update(revision="b1"), "revision"),
        (lambda r: r.update(version="2.0"), "version"),
        (lambda r: r.update(gate="PASS"), "gate"),
        (lambda r: r["results"].clear(), "selected IDs"),
        (lambda r: r["results"].append(r["results"][0]), "selected IDs"),
        (lambda r: r["results"][0].update(expected="DENY", status="PASS"), "P3"),
        (lambda r: r["results"][0].update(status="ERROR"), "incomplete"),
    ],
)
def test_network_reply_is_bound_to_request(diagnostic_exchange, change, reason):
    fixture, request, reply = diagnostic_exchange
    change(reply)
    with pytest.raises(RunnerError, match=reason):
        parse_network_response(fixture, request, json.dumps(reply))


@pytest.mark.parametrize(
    "field, value",
    [
        ("src", "10.42.10.10"),  # T4 also targets the same DB and port.
        ("dst", "10.42.20.10"),
        ("src", 170529802),
        ("sport", 0),
        ("sport", 65536),
        ("sport", True),
        ("port", 8000),
        ("port", "5432"),
        ("port", 5432.0),
        ("listener", "down"),
        ("tcp", "connected"),
        ("fw", "accept"),
        ("packets_before", -1),
        ("packets_before", False),
        ("packets_after", 4),
        ("packets_after", 3),
        ("packets_after", 6.0),
        ("packets_after", "6"),
        ("unknown", True),
    ],
)
def test_reject_invalid_deny_evidence(diagnostic_exchange, field, value):
    fixture, request, reply = diagnostic_exchange
    reply["results"][0]["evidence"][field] = value
    with pytest.raises(RunnerError, match="T3:"):
        parse_network_response(fixture, request, json.dumps(reply))


@pytest.mark.parametrize("missing", ["listener", "sport", "tcp", "fw", "packets_after"])
def test_missing_inline_fields_are_errors(diagnostic_exchange, missing):
    fixture, request, reply = diagnostic_exchange
    del reply["results"][0]["evidence"][missing]
    with pytest.raises(RunnerError, match=missing):
        parse_network_response(fixture, request, json.dumps(reply))


def test_n03_requires_inline_evidence(diagnostic_exchange):
    fixture, request, reply = diagnostic_exchange
    reply["results"][0]["evidence"] = "T3.log"
    with pytest.raises(RunnerError, match="invalid N03 evidence"):
        parse_network_response(fixture, request, json.dumps(reply))


def test_unreachable_requires_a_different_evidence_contract(diagnostic_exchange):
    fixture, request, reply = diagnostic_exchange
    reply["results"][0]["actual"] = "UNREACHABLE"
    with pytest.raises(RunnerError, match="unsupported"):
        parse_network_response(fixture, request, json.dumps(reply))


def test_allow_requires_a_connection_and_an_increased_accept_counter(
    diagnostic_exchange,
):
    fixture, request, reply = diagnostic_exchange
    row = reply["results"][0]
    row.update(actual="ALLOW", status="PASS", ms=0.2)
    with pytest.raises(RunnerError, match="contradict ALLOW"):
        parse_network_response(fixture, request, json.dumps(reply))
    row["evidence"].update(tcp="connected", fw="accept", packets_after=4)
    with pytest.raises(RunnerError, match="counter"):
        parse_network_response(fixture, request, json.dumps(reply))
    row["evidence"]["packets_after"] = 5
    parsed = parse_network_response(fixture, request, json.dumps(reply))
    assert parsed.results[0].status == "PASS"
