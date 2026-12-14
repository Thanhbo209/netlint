from ipaddress import IPv4Address
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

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


if __name__ == "__main__":
    from app.parsers.yaml_loader import yaml_loader

    data = yaml_loader("S1")
    baseline = Snapshot.model_validate(data["baseline"])
    candidate = Snapshot.model_validate(data["candidate"])

    print(baseline.revision)
    print(candidate.revision)

    print(baseline.routes["R1"].via)
    print(type(baseline.routes["R1"].via))

    print(baseline.attachments["A1"].state)

    print(baseline.allow["F3"])
    print("F3" in candidate.allow)
