import pytest
from pydantic import ValidationError

from app.engines.diff import keyed_diff
from app.schemas.contract import Contract


def test_s1_contract_preserves_removed_rule_for_diff(s1):
    contract = Contract.model_validate(s1)
    probe = contract.test_cases.tests["T3"]
    flow = contract.policies.flows[probe.policy]

    assert contract.model_dump(mode="json", by_alias=True) == s1
    assert keyed_diff(contract.baseline, contract.candidate) == [
        {
            "id": "F3",
            "op": "remove",
            "before": [flow.src, flow.dst, flow.proto, flow.port],
            "after": None,
        }
    ]


@pytest.mark.parametrize(
    "document", ["baseline", "candidate", "policies", "test-cases"]
)
def test_all_documents_must_reference_the_same_topology(s1, document):
    s1[document]["topology"] = "lab2"

    with pytest.raises(ValidationError) as exc:
        Contract.model_validate(s1)

    assert f"{document}.topology: expected lab1, got lab2" in str(exc.value)


@pytest.mark.parametrize("document", ["baseline", "candidate"])
@pytest.mark.parametrize(
    "section, key, field, value, expected",
    [
        ("routes", "R1", "node", "r99", "node: unknown node r99"),
        ("routes", "R1", "dst", ["dmz", "missing"], "dst: unknown network missing"),
        ("attachments", "A1", "node", "missing", "node: unknown node missing"),
        ("attachments", "A1", "network", "guest", "network: unknown network guest"),
        ("allow", "F1", 0, "missing", "src: unknown node missing"),
        ("allow", "F1", 1, "missing", "dst: unknown node missing"),
    ],
)
def test_snapshot_references(s1, document, section, key, field, value, expected):
    s1[document][section][key][field] = value

    with pytest.raises(ValidationError) as exc:
        Contract.model_validate(s1)

    assert f"{document}.{section}.{key}.{expected}" in str(exc.value)


@pytest.mark.parametrize("endpoint", ["src", "dst"])
def test_policy_endpoints_must_exist(s1, endpoint):
    s1["policies"]["flows"]["P3"][endpoint] = "missing"

    with pytest.raises(ValidationError) as exc:
        Contract.model_validate(s1)

    assert f"policies.flows.P3.{endpoint}: unknown node missing" in str(exc.value)


def test_probe_must_reference_an_existing_policy(s1):
    s1["test-cases"]["tests"]["T3"]["policy"] = "P99"

    with pytest.raises(
        ValidationError, match=r"test-cases\.tests\.T3\.policy: unknown policy P99"
    ):
        Contract.model_validate(s1)


def test_required_route_destinations_must_exist(s1):
    s1["policies"]["require_routes"]["R1"].append("missing")

    with pytest.raises(
        ValidationError, match=r"require_routes\.R1: unknown network missing"
    ):
        Contract.model_validate(s1)


@pytest.mark.parametrize(
    "section, key, kind",
    [("routes", "R1", "route"), ("attachments", "A1", "attachment")],
)
def test_candidate_cannot_supply_a_missing_baseline_reference(s1, section, key, kind):
    del s1["baseline"][section][key]

    with pytest.raises(ValidationError, match=f"unknown baseline {kind} {key}"):
        Contract.model_validate(s1)


@pytest.mark.parametrize("section, key", [("routes", "R1"), ("attachments", "A1")])
def test_candidate_removal_reaches_the_diff(s1, section, key):
    del s1["candidate"][section][key]

    contract = Contract.model_validate(s1)
    changes = keyed_diff(contract.baseline, contract.candidate)

    assert {
        "id": key,
        "op": "remove",
        "before": s1["baseline"][section][key],
        "after": None,
    } in changes
