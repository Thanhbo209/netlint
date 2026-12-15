"""Model potential impact using the service dependencies declared in topology.yaml."""

import networkx as nx

from app.schemas.contract import Topology


def build_service_graph(topology: Topology) -> nx.DiGraph:
    """Return a directed graph of services, with edges from provider to consumer."""
    graph = nx.DiGraph()
    # A service can share a host with another service or have no dependencies.
    for service, host in sorted(topology.services.items()):
        graph.add_node(service, host=host)

    # YAML lists what each consumer needs. Impact propagates in reverse.
    for consumer, providers in sorted(topology.depends_on.items()):
        for provider in sorted(providers):
            graph.add_edge(provider, consumer)

    return graph


if __name__ == "__main__":
    import json

    from app.parsers.yaml_loader import yaml_loader

    topology = Topology.model_validate(yaml_loader("S1")["topology"])
    graph = build_service_graph(topology)
    services = {
        service: {"host": host, "consumers": list(graph.successors(service))}
        for service, host in graph.nodes(data="host")
    }
    print(json.dumps(services, indent=2))
