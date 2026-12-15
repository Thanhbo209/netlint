# Dev D02: kiểm tra kiểu IP trước khi Pydantic ép số và đối chiếu các cặp subnet.
from ipaddress import IPv4Address, IPv4Network
from itertools import combinations
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    model_validator,
)

# Id type assumes IDs are nonempty strings without whitespace
Id = Annotated[str, Field(pattern=r"^\S+$")]
# Valid TCP port range: 1–65535 inclusive
Port = Annotated[int, Field(strict=True, ge=1, le=65535)]


def _unique_ids(ids: list[str]) -> list[str]:
    # Dev D01: loader chỉ bắt khóa trùng trong map, cần kiểm tra riêng danh sách ID.
    seen = set()
    for value in ids:
        if value in seen:
            raise ValueError(f"duplicate ID {value!r}")
        seen.add(value)
    return ids


IdList = Annotated[list[Id], AfterValidator(_unique_ids)]


def _ip_input(value: object) -> object:
    # Dev D02: Pydantic có thể đổi số nguyên thành IPv4 và che mất lỗi kiểu trong YAML.
    if not isinstance(value, (str, IPv4Address, IPv4Network)):
        # Dev D02: Pydantic v2 cần ValueError để gắn lỗi vào đường dẫn trường.
        raise ValueError("expected a textual IPv4 address or subnet")  # noqa: TRY004
    return value


Address = Annotated[IPv4Address, BeforeValidator(_ip_input)]
Subnet = Annotated[IPv4Network, BeforeValidator(_ip_input)]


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
    # Dev D01: một đích hoặc một attachment chỉ được yêu cầu một lần trong mỗi danh sách.
    require_routes: dict[Id, IdList]
    require_connected: IdList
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
    # Dev D01: chặn bộ test rỗng để tránh kết quả hợp lệ khi thiếu toàn bộ phép thử.
    tests: dict[Id, Probe] = Field(min_length=1)


# ==========================================
# Baseline & Candidate
# ==========================================
class Route(ContractModel):
    node: Id
    # Dev D02: route cần ít nhất một đích, cấm lặp trước khi so sánh theo tập.
    dst: IdList = Field(min_length=1)
    # Dev D02: chỉ nhận địa chỉ next hop tường minh trong YAML.
    via: Address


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
    # Dev N01: CIDR và IP phải đọc được trực tiếp từ sơ đồ mạng.
    networks: dict[Id, Subnet]
    # Dev N01: mỗi node cần interface. Mỗi phụ thuộc dịch vụ chỉ khai báo một lần.
    nodes: dict[Id, Annotated[dict[Id, Address], Field(min_length=1)]]
    services: dict[Id, Id]
    depends_on: dict[Id, IdList]

    @model_validator(mode="after")
    def check_topology(self) -> Self:
        # Dev N01: mỗi bridge phải có dải địa chỉ riêng.
        for left, right in combinations(self.networks, 2):
            if self.networks[left].overlaps(self.networks[right]):
                raise ValueError(f"networks.{left} and networks.{right} overlap")

        seen: dict[IPv4Address, str] = {}

        for node, interfaces in self.nodes.items():
            for network, ip in interfaces.items():
                location = f"nodes.{node}.{network}"

                if network not in self.networks:
                    raise ValueError(f"{location}: unknown network")

                # Dev N01: loại địa chỉ mạng, broadcast và IP đầu dành cho gateway.
                subnet = self.networks[network]
                if ip not in subnet:
                    raise ValueError(f"{location}: {ip} outside subnet")

                if subnet.num_addresses < 4 or ip in (
                    subnet.network_address,
                    subnet[1],
                    subnet.broadcast_address,
                ):
                    raise ValueError(f"{location}: reserved IP {ip}")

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

        # Dev D02: dùng chung bảng IP của topology cho baseline và candidate.
        owners = {
            ip: (node, network)
            for node, interfaces in self.topology.nodes.items()
            for network, ip in interfaces.items()
        }
        self._check_snapshot("baseline", self.baseline, owners)
        self._check_snapshot("candidate", self.candidate, owners)
        self._check_policies()

        for key, probe in self.test_cases.tests.items():
            if probe.policy not in self.policies.flows:
                raise ValueError(
                    f"test-cases.tests.{key}.policy: unknown policy {probe.policy}"
                )
        return self

    def _check_snapshot(
        self, name: str, snapshot: Snapshot, owners: dict[IPv4Address, tuple[str, str]]
    ) -> None:
        for key, route in snapshot.routes.items():
            path = f"{name}.routes.{key}"
            if route.node not in self.topology.nodes:
                raise ValueError(f"{path}.node: unknown node {route.node}")
            # Dev D02: via phải là IP của node khác trên bridge nối trực tiếp.
            neighbor = owners.get(route.via)
            if (
                neighbor is None
                or neighbor[0] == route.node
                or neighbor[1] not in self.topology.nodes[route.node]
            ):
                raise ValueError(
                    f"{path}.via: {route.via} is not a direct neighbor of {route.node}"
                )
            for network in route.dst:
                if network not in self.topology.networks:
                    raise ValueError(f"{path}.dst: unknown network {network}")

        for key, link in snapshot.attachments.items():
            path = f"{name}.attachments.{key}"
            if link.node not in self.topology.nodes:
                raise ValueError(f"{path}.node: unknown node {link.node}")
            if link.network not in self.topology.networks:
                raise ValueError(f"{path}.network: unknown network {link.network}")
            # Dev D02: S4 được ngắt kết nối nhưng cặp node và mạng phải tồn tại.
            if link.network not in self.topology.nodes[link.node]:
                raise ValueError(
                    f"{path}.network: {link.node} has no interface on {link.network}"
                )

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
