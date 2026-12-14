from ipaddress import IPv4Address, IPv4Network
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    model_validator,
)

# Id type assumes IDs are nonempty strings without whitespace
Id = Annotated[str, Field(pattern=r"^\S+$")]
# Valid TCP port range: 1–65535 inclusive
Port = Annotated[int, Field(strict=True, ge=1, le=65535)]


# ==========================================
# Base Contract
# ==========================================


class ContractModel(BaseModel):
    # 'forbid': Providing extra data is not permitted, and a ValidationError will be raised
    model_config = ConfigDict(extra="forbid")


# ==========================================
# Base Document
# ==========================================


class Document(ContractModel):
    version: Literal["1.0"]


class LabDocument(Document):
    topology: Id


# ==========================================
# Policies
# ==========================================


class Flow(ContractModel):
    src: Id
    dst: Id
    proto: Literal["tcp"]  # Literal restricts a field to specific values.
    port: Port
    expect: Literal["ALLOW", "DENY"]  # Literal restricts a field to specific values.


class Policies(LabDocument):
    default: Literal["deny"]
    require_routes: dict[Id, list[Id]]
    require_connected: list[Id]
    flows: dict[Id, Flow]


# ==========================================
# Test-cases
# ==========================================


class Probe(ContractModel):
    type: Literal["tcp"]
    policy: Id
    always: StrictBool


class TestCases(LabDocument):
    timeout_ms: Annotated[int, Field(strict=True, gt=0)]
    tests: dict[Id, Probe]


# ==========================================
# Baseline & Candidate
# ==========================================
class Route(ContractModel):
    node: Id
    dst: list[Id]
    via: IPv4Address


class Attachment(ContractModel):
    node: Id
    network: Id
    state: Literal["connected", "disconnected"]


AllowRules = tuple[Id, Id, Literal["tcp"], Port]


class Snapshot(LabDocument):
    revision: Id
    routes: dict[Id, Route]
    attachments: dict[Id, Attachment]
    default: Literal["drop"]
    allow: dict[Id, AllowRules]


# ==========================================
# Topology
# ==========================================


class Topology(Document):
    id: Id
    networks: dict[Id, IPv4Network]
    nodes: dict[Id, dict[Id, IPv4Address]]
    services: dict[Id, Id]
    depends_on: dict[Id, list[Id]]

    @model_validator(mode="after")
    def check_topology(self) -> Self:
        seen: dict[IPv4Address, str] = {}

        for node, interfaces in self.nodes.items():
            for network, ip in interfaces.items():
                location = f"nodes.{node}.{network}"

                if network not in self.networks:
                    raise ValueError(f"{location}: unknown network")

                if ip not in self.networks[network]:
                    raise ValueError(f"{location}: {ip} outside subnet")

                if ip in seen:
                    raise ValueError(f"{location}: duplicate IP {ip} at {seen[ip]}")

                seen[ip] = location

        for service, node in self.services.items():
            if node not in self.nodes:
                raise ValueError(f"services.{service}: unknown node {node}")

        for service, dependencies in self.depends_on.items():
            for name in [service, *dependencies]:
                if name not in self.services:
                    raise ValueError(f"depends_on.{service}: unknown service {name}")
        return self


class Contract(ContractModel):
    """The five v1 YAML documents, validated together before computing a diff."""

    topology: Topology
    baseline: Snapshot
    candidate: Snapshot
    policies: Policies
    test_cases: TestCases = Field(alias="test-cases")

    @model_validator(mode="after")
    def check_references(self) -> Self:
        documents = {
            "baseline": self.baseline,
            "candidate": self.candidate,
            "policies": self.policies,
            "test-cases": self.test_cases,
        }
        for name, document in documents.items():
            if document.topology != self.topology.id:
                raise ValueError(
                    f"{name}.topology: expected {self.topology.id}, got {document.topology}"
                )

        self._check_snapshot("baseline", self.baseline)
        self._check_snapshot("candidate", self.candidate)
        self._check_policies()

        for key, probe in self.test_cases.tests.items():
            if probe.policy not in self.policies.flows:
                raise ValueError(
                    f"test-cases.tests.{key}.policy: unknown policy {probe.policy}"
                )
        return self

    def _check_snapshot(self, name: str, snapshot: Snapshot) -> None:
        for key, route in snapshot.routes.items():
            path = f"{name}.routes.{key}"
            if route.node not in self.topology.nodes:
                raise ValueError(f"{path}.node: unknown node {route.node}")
            for network in route.dst:
                if network not in self.topology.networks:
                    raise ValueError(f"{path}.dst: unknown network {network}")

        for key, link in snapshot.attachments.items():
            path = f"{name}.attachments.{key}"
            if link.node not in self.topology.nodes:
                raise ValueError(f"{path}.node: unknown node {link.node}")
            if link.network not in self.topology.networks:
                raise ValueError(f"{path}.network: unknown network {link.network}")

        for key, (src, dst, _, _) in snapshot.allow.items():
            self._check_endpoints(f"{name}.allow.{key}", src, dst)

    def _check_endpoints(self, path: str, src: str, dst: str) -> None:
        if src not in self.topology.nodes:
            raise ValueError(f"{path}.src: unknown node {src}")
        if dst not in self.topology.nodes:
            raise ValueError(f"{path}.dst: unknown node {dst}")

    def _check_policies(self) -> None:
        for key, flow in self.policies.flows.items():
            self._check_endpoints(f"policies.flows.{key}", flow.src, flow.dst)

        # A candidate can remove required resources. Keep those changes for the
        # diff and policy checks by resolving trusted IDs against the baseline.
        for key, destinations in self.policies.require_routes.items():
            if key not in self.baseline.routes:
                raise ValueError(
                    f"policies.require_routes: unknown baseline route {key}"
                )
            for network in destinations:
                if network not in self.topology.networks:
                    raise ValueError(
                        f"policies.require_routes.{key}: unknown network {network}"
                    )

        for key in self.policies.require_connected:
            if key not in self.baseline.attachments:
                raise ValueError(
                    f"policies.require_connected: unknown baseline attachment {key}"
                )


if __name__ == "__main__":
    from app.parsers.yaml_loader import yaml_loader

    contract = Contract.model_validate(yaml_loader("S1"))
    probe = contract.test_cases.tests["T3"]
    flow = contract.policies.flows[probe.policy]
    print(contract.topology.id, contract.baseline.revision, contract.candidate.revision)
    print(probe.policy, flow.src, flow.dst, flow.port)
