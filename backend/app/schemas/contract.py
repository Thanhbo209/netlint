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


if __name__ == "__main__":
    from app.parsers.yaml_loader import yaml_loader

    data = yaml_loader("S1")
    topology = Topology.model_validate(data["topology"])

    print(topology.id)
    print(topology.networks["app"])
    print(topology.nodes["api"]["app"])
    print(topology.services["orders"])
    print(topology.depends_on["orders"])
