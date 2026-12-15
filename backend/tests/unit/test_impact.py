from copy import deepcopy

import networkx as nx
import pytest

from app.engines.diff import keyed_diff
from app.engines.impact import (
    ImpactMappingError,
    analyze_impact,
    build_service_graph,
    map_changes_to_probes,
)
from app.schemas.contract import Contract, Topology


def test_s1_providers_point_to_consumers(s1):
    graph = build_service_graph(Topology.model_validate(s1["topology"]))

    assert graph.is_directed()
    assert dict(graph.nodes(data="host")) == {
        "postgres": "db",
        "orders": "api",
        "http": "web",
    }
    assert set(graph.edges) == {("postgres", "orders"), ("orders", "http")}
    assert nx.shortest_path(graph, "postgres", "http") == ["postgres", "orders", "http"]
    assert nx.descendants(graph, "http") == set()


def test_independent_services_on_the_same_host_stay_distinct(s1):
    raw = s1["topology"]
    raw["services"]["metrics"] = "api"
    graph = build_service_graph(Topology.model_validate(raw))

    assert graph.nodes["metrics"]["host"] == graph.nodes["orders"]["host"]
    assert graph.degree("metrics") == 0
    assert nx.descendants(graph, "postgres") == {"orders", "http"}


def test_graph_order_is_stable_across_equivalent_yaml(s1):
    raw = s1["topology"]
    raw["services"]["cache"] = "db"
    raw["depends_on"] = {"orders": ["postgres", "cache"], "http": ["cache", "orders"]}
    first = build_service_graph(Topology.model_validate(raw))

    raw["services"] = dict(reversed(raw["services"].items()))
    raw["depends_on"] = {"http": ["orders", "cache"], "orders": ["cache", "postgres"]}
    second = build_service_graph(Topology.model_validate(raw))

    assert set(first.successors("cache")) == {"orders", "http"}
    assert set(first.predecessors("orders")) == {"postgres", "cache"}
    assert list(first.nodes) == list(second.nodes)
    assert list(first.edges) == list(second.edges)


def test_graph_preserves_circular_dependencies(s1):
    raw = s1["topology"]
    raw["depends_on"]["postgres"] = ["http"]
    graph = build_service_graph(Topology.model_validate(raw))

    assert set(graph.edges) == {
        ("postgres", "orders"),
        ("orders", "http"),
        ("http", "postgres"),
    }


@pytest.fixture
def unchanged(s1):
    s1["candidate"] = deepcopy(s1["baseline"])
    return s1


def impact(raw):
    contract = Contract.model_validate(raw)
    return analyze_impact(contract, keyed_diff(contract.baseline, contract.candidate))


def test_s1_deleted_rule_reaches_web_through_old_flow(s1):
    assert impact(s1) == [
        {"node": "T3", "path": ["F3", "T3"]},
        {"node": "postgres", "path": ["F3", "T3", "postgres"]},
        {"node": "orders", "path": ["F3", "T3", "postgres", "orders"]},
        {"node": "http", "path": ["F3", "T3", "postgres", "orders", "http"]},
    ]


def test_unchanged_snapshot_has_no_impact(unchanged):
    assert impact(unchanged) == []


def test_s2_exposure_only_identifies_the_deny_probe(unchanged):
    unchanged["candidate"]["allow"]["F4"] = ["web", "db", "tcp", 5432]
    assert impact(unchanged) == [{"node": "T4", "path": ["F4", "T4"]}]


def test_s5_rename_maps_both_ids_without_traversing_back_to_db(unchanged):
    rules = unchanged["candidate"]["allow"]
    rules["F2b"] = rules.pop("F2")
    contract = Contract.model_validate(unchanged)
    changes = keyed_diff(contract.baseline, contract.candidate)

    assert map_changes_to_probes(contract, changes) == {"F2": {"T2"}, "F2b": {"T2"}}
    expected = [
        {"node": "T2", "path": ["F2", "T2"]},
        {"node": "orders", "path": ["F2", "T2", "orders"]},
        {"node": "http", "path": ["F2", "T2", "orders", "http"]},
    ]
    assert analyze_impact(contract, changes) == expected
    assert analyze_impact(contract, changes[::-1]) == expected


def test_update_matches_old_and_new_tuples_and_prefers_shorter_paths(unchanged):
    rules = unchanged["candidate"]["allow"]
    rules["F3"] = rules["F2"]
    assert impact(unchanged) == [
        {"node": "T2", "path": ["F3", "T2"]},
        {"node": "T3", "path": ["F3", "T3"]},
        {"node": "orders", "path": ["F3", "T2", "orders"]},
        {"node": "postgres", "path": ["F3", "T3", "postgres"]},
        {"node": "http", "path": ["F3", "T2", "orders", "http"]},
    ]


def test_cycle_visits_each_service_once(s1):
    s1["topology"]["depends_on"]["postgres"] = ["http"]
    assert [item["node"] for item in impact(s1)] == ["T3", "postgres", "orders", "http"]


def test_mapping_uses_policy_references_and_includes_every_probe(s1):
    tests = s1["test-cases"]["tests"]
    tests["db-check"] = tests.pop("T3")
    tests["replica-check"] = tests["db-check"].copy()
    assert [item["node"] for item in impact(s1)] == [
        "db-check",
        "replica-check",
        "postgres",
        "orders",
        "http",
    ]


def test_s3_route_change_requires_full(unchanged):
    unchanged["candidate"]["routes"]["R1"]["dst"].remove("data")
    with pytest.raises(ImpactMappingError, match="R1"):
        impact(unchanged)


def test_s4_attachment_change_requires_full(unchanged):
    unchanged["candidate"]["attachments"]["A1"]["state"] = "disconnected"
    with pytest.raises(ImpactMappingError, match="A1"):
        impact(unchanged)


def test_s7_missing_probe_requires_full(unchanged):
    rules = unchanged["candidate"]["allow"]
    rules["F2b"] = rules.pop("F2")
    del unchanged["test-cases"]["tests"]["T2"]
    with pytest.raises(ImpactMappingError, match="no probe for P2"):
        impact(unchanged)


def test_known_old_tuple_cannot_hide_unmapped_new_port(unchanged):
    unchanged["candidate"]["allow"]["F3"][3] = 5433
    with pytest.raises(ImpactMappingError, match=r"F3\.after: no policy"):
        impact(unchanged)


def test_same_host_services_require_full_when_port_ownership_is_unknown(s1):
    s1["topology"]["services"]["cache"] = "db"
    with pytest.raises(ImpactMappingError, match="T3.*db"):
        impact(s1)
