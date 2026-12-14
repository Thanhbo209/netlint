import pytest
from pydantic import ValidationError

from app.schemas.contract import Policies, Snapshot
from app.schemas.contract import TestCases as ProbeSuite


def test_s1_removed_rule_is_valid(s1):
    before = Snapshot.model_validate(s1["baseline"])
    after = Snapshot.model_validate(s1["candidate"])

    assert before.allow["F3"] == ("api", "db", "tcp", 5432)
    assert "F3" not in after.allow


def test_s1_probe_resolves_to_expected_flow(s1):
    probes = ProbeSuite.model_validate(s1["test-cases"])
    policies = Policies.model_validate(s1["policies"])

    probe = probes.tests["T3"]
    assert probe.policy == "P3"
    assert probe.always is False
    flow = policies.flows[probe.policy]
    assert (flow.src, flow.dst, flow.proto, flow.port) == ("api", "db", "tcp", 5432)
    assert flow.expect == "ALLOW"


@pytest.mark.parametrize("version", [1.0, "2.0"])
def test_contract_requires_v1_string(s1, version):
    s1["baseline"]["version"] = version

    with pytest.raises(ValidationError) as exc:
        Snapshot.model_validate(s1["baseline"])

    assert exc.value.errors()[0]["loc"] == ("version",)


@pytest.mark.parametrize("port", [1, 65535])
def test_valid_port_boundaries(s1, port):
    s1["baseline"]["allow"]["F3"][3] = port

    snapshot = Snapshot.model_validate(s1["baseline"])
    assert snapshot.allow["F3"][3] == port


@pytest.mark.parametrize("port", [0, 65536, "5432", True, 5432.0])
def test_invalid_port(s1, port):
    s1["baseline"]["allow"]["F3"][3] = port

    with pytest.raises(ValidationError) as exc:
        Snapshot.model_validate(s1["baseline"])

    assert exc.value.errors()[0]["loc"] == ("allow", "F3", 3)


def test_allow_rule_requires_a_port(s1):
    s1["baseline"]["allow"]["F3"] = ["api", "db", "tcp"]

    with pytest.raises(ValidationError) as exc:
        Snapshot.model_validate(s1["baseline"])

    assert exc.value.errors()[0]["loc"] == ("allow", "F3", 3)


def test_route_rejects_invalid_next_hop(s1):
    s1["candidate"]["routes"]["R1"]["via"] = "10.42.1.999"

    with pytest.raises(ValidationError) as exc:
        Snapshot.model_validate(s1["candidate"])

    assert exc.value.errors()[0]["loc"] == ("routes", "R1", "via")


def test_disconnected_attachment_is_a_valid_candidate_change(s1):
    s1["candidate"]["attachments"]["A1"]["state"] = "disconnected"

    snapshot = Snapshot.model_validate(s1["candidate"])
    assert snapshot.attachments["A1"].state == "disconnected"


def test_unknown_flow_field(s1):
    s1["policies"]["flows"]["P3"]["priority"] = 1

    with pytest.raises(ValidationError) as exc:
        Policies.model_validate(s1["policies"])

    error = exc.value.errors()[0]
    assert error["loc"] == ("flows", "P3", "priority")
    assert error["type"] == "extra_forbidden"


def test_probe_rejects_quoted_boolean(s1):
    s1["test-cases"]["tests"]["T3"]["always"] = "false"

    with pytest.raises(ValidationError) as exc:
        ProbeSuite.model_validate(s1["test-cases"])

    assert exc.value.errors()[0]["loc"] == ("tests", "T3", "always")


@pytest.mark.parametrize("timeout", [0, -1, "1500"])
def test_timeout_requires_a_positive_integer(s1, timeout):
    s1["test-cases"]["timeout_ms"] = timeout

    with pytest.raises(ValidationError) as exc:
        ProbeSuite.model_validate(s1["test-cases"])

    assert exc.value.errors()[0]["loc"] == ("timeout_ms",)
