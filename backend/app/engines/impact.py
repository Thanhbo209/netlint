"""Model potential impact using the service dependencies declared in topology.yaml."""

from collections import defaultdict, deque

import networkx as nx

from app.schemas.contract import AllowRules, Contract, Topology


class ImpactMappingError(ValueError):
    """The caller must use Full coverage because targeted analysis is incomplete."""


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


def map_changes_to_probes(
    contract: Contract, changes: list[dict]
) -> dict[str, set[str]]:
    """Match each changed rule to all probes for its old and new flow tuples."""
    policies: dict[AllowRules, list[str]] = defaultdict(list)
    for policy_id, flow in contract.policies.flows.items():
        policies[flow.src, flow.dst, flow.proto, flow.port].append(policy_id)

    probes: dict[str, set[str]] = defaultdict(set)
    for probe_id, probe in contract.test_cases.tests.items():
        probes[probe.policy].add(probe_id)

    matched = {}
    for change in changes:
        rule_id = change["id"]
        matched[rule_id] = set()
        for side in ("before", "after"):
            value = change[side]
            if value is None:
                continue
            # keyed_diff emits arrays for allow rules and objects for routes/attachments.
            if not isinstance(value, list):
                raise ImpactMappingError(
                    f"{rule_id}: route or attachment requires Full"
                )
            key = tuple(value)
            if key not in policies:
                raise ImpactMappingError(f"{rule_id}.{side}: no policy for {key}")
            for policy_id in policies[key]:
                if not probes[policy_id]:
                    raise ImpactMappingError(f"{rule_id}: no probe for {policy_id}")
                matched[rule_id].update(probes[policy_id])
    return matched


def analyze_impact(contract: Contract, changes: list[dict]) -> list[dict]:
    """Return one shortest explanation per probe and potentially affected service.

    Both snapshots share a service topology. Seed it with the union of the old
    and new rule mappings so removing an edge still leaves a trace.
    """
    matched = map_changes_to_probes(contract, changes)
    graph = build_service_graph(contract.topology)
    by_host = defaultdict(list)
    for service, host in graph.nodes(data="host"):
        by_host[host].append(service)

    probe_paths = {}
    service_paths = {}
    for rule_id in sorted(matched):
        for probe_id in sorted(matched[rule_id]):
            if probe_id in probe_paths:
                continue
            probe_paths[probe_id] = [rule_id, probe_id]
            probe = contract.test_cases.tests[probe_id]
            flow = contract.policies.flows[probe.policy]
            # A DENY probe checks for exposure, not a dependency on that service.
            if flow.expect == "DENY":
                continue
            providers = by_host[flow.dst]
            if len(providers) != 1:
                raise ImpactMappingError(
                    f"{probe_id}: expected one service on {flow.dst}, found {len(providers)}"
                )
            provider = providers[0]
            service_paths.setdefault(provider, [rule_id, probe_id, provider])

    # Seed every direct hit before BFS. Saved paths double as the visited set.
    queue = deque(service_paths)
    while queue:
        provider = queue.popleft()
        for consumer in graph.successors(provider):
            if consumer not in service_paths:
                service_paths[consumer] = [*service_paths[provider], consumer]
                queue.append(consumer)

    return [
        {"node": node, "path": path}
        for paths in (probe_paths, service_paths)
        for node, path in paths.items()
    ]


if __name__ == "__main__":
    import json

    from app.engines.diff import keyed_diff
    from app.parsers.yaml_loader import yaml_loader

    contract = Contract.model_validate(yaml_loader("S1"))
    changes = keyed_diff(contract.baseline, contract.candidate)
    print(
        json.dumps(
            {"diff": changes, "impact": analyze_impact(contract, changes)}, indent=2
        )
    )
