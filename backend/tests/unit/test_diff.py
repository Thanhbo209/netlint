from copy import deepcopy

import pytest

from app.engines.diff import keyed_diff
from app.schemas.contract import Snapshot


@pytest.fixture
def baseline(s1):
    return Snapshot.model_validate(s1["baseline"])


@pytest.fixture
def candidate(s1):
    """Start each simulated change from the baseline, before S1 removes F3."""
    return deepcopy(s1["baseline"])


def test_s1_removal_preserves_original_destination(baseline, s1):
    after = Snapshot.model_validate(s1["candidate"])

    assert keyed_diff(baseline, after) == [
        {
            "id": "F3",
            "op": "remove",
            "before": ["api", "db", "tcp", 5432],
            "after": None,
        }
    ]


def test_s2_add_rule(baseline, candidate):
    candidate["allow"]["F4"] = ["web", "db", "tcp", 5432]

    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == [
        {
            "id": "F4",
            "op": "add",
            "before": None,
            "after": ["web", "db", "tcp", 5432],
        }
    ]


def test_s3_remove_route_destination(baseline, candidate):
    candidate["routes"]["R1"]["dst"].remove("data")

    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == [
        {
            "id": "R1",
            "op": "update",
            "before": {"node": "r1", "dst": ["dmz", "app", "data"], "via": "10.42.1.3"},
            "after": {"node": "r1", "dst": ["dmz", "app"], "via": "10.42.1.3"},
        }
    ]


def test_s4_disconnect_attachment(baseline, candidate):
    candidate["attachments"]["A1"]["state"] = "disconnected"

    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == [
        {
            "id": "A1",
            "op": "update",
            "before": {"node": "api", "network": "app", "state": "connected"},
            "after": {"node": "api", "network": "app", "state": "disconnected"},
        }
    ]


def test_s5_rename_is_removal_and_addition(baseline, candidate):
    rules = candidate["allow"]
    rules["F2b"] = rules.pop("F2")
    flow = ["web", "api", "tcp", 8000]

    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == [
        {"id": "F2", "op": "remove", "before": flow, "after": None},
        {"id": "F2b", "op": "add", "before": None, "after": flow},
    ]


def test_identical_snapshots_have_no_changes(baseline, candidate):
    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == []


def test_revision_only_change_is_ignored(baseline, candidate):
    candidate["revision"] = "c42"
    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == []


def test_mapping_order_is_ignored(baseline, candidate):
    for section in ("routes", "allow"):
        candidate[section] = dict(reversed(candidate[section].items()))

    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == []


def test_destination_order_is_ignored_but_endpoint_order_matters(baseline, candidate):
    # Dev D02: đảo đích route là đổi thứ tự, đảo nguồn và đích TCP là đổi luật.
    candidate["routes"]["R1"]["dst"].reverse()
    candidate["allow"]["F3"][:2] = ["db", "api"]
    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == [
        {
            "id": "F3",
            "op": "update",
            "before": ["api", "db", "tcp", 5432],
            "after": ["db", "api", "tcp", 5432],
        }
    ]


def test_port_change_updates_existing_rule(baseline, candidate):
    candidate["allow"]["F1"][3] = 443

    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == [
        {
            "id": "F1",
            "op": "update",
            "before": ["client", "web", "tcp", 80],
            "after": ["client", "web", "tcp", 443],
        }
    ]


def test_mixed_changes_have_stable_order(baseline, candidate):
    candidate["routes"]["R1"]["dst"].remove("data")
    candidate["attachments"]["A1"]["state"] = "disconnected"
    del candidate["allow"]["F3"]
    candidate["allow"]["F4"] = ["web", "db", "tcp", 5432]
    changes = keyed_diff(baseline, Snapshot.model_validate(candidate))

    assert [(item["id"], item["op"]) for item in changes] == [
        ("R1", "update"),
        ("A1", "update"),
        ("F3", "remove"),
        ("F4", "add"),
    ]
    candidate["allow"] = dict(reversed(candidate["allow"].items()))
    assert keyed_diff(baseline, Snapshot.model_validate(candidate)) == changes


def test_diff_does_not_print_or_mutate_snapshots(baseline, s1, capsys):
    after = Snapshot.model_validate(s1["candidate"])
    original = deepcopy((baseline, after))

    keyed_diff(baseline, after)

    assert (baseline, after) == original
    assert capsys.readouterr().out == ""
