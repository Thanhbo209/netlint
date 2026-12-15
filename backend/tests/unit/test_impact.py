import networkx as nx

from app.engines.impact import build_service_graph
from app.schemas.contract import Topology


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
