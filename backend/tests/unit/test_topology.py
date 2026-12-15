from ipaddress import IPv4Address, IPv4Network

import pytest
from pydantic import ValidationError

from app.schemas.contract import Topology


def test_s1_network_and_interface_types(s1):
    topology = Topology.model_validate(s1["topology"])

    assert topology.networks["app"] == IPv4Network("10.42.20.0/24")
    assert topology.nodes["api"]["app"] == IPv4Address("10.42.20.10")


def test_duplicate_ip(s1):
    nodes = s1["topology"]["nodes"]
    nodes["r1"]["edge"] = nodes["client"]["edge"]

    with pytest.raises(ValidationError, match="duplicate IP"):
        Topology.model_validate(s1["topology"])


def test_ip_outside_subnet(s1):
    s1["topology"]["nodes"]["api"]["app"] = "10.42.10.99"

    with pytest.raises(ValidationError, match="outside subnet"):
        Topology.model_validate(s1["topology"])


def test_interface_references_unknown_network(s1):
    s1["topology"]["nodes"]["api"]["missing"] = "10.42.99.10"

    with pytest.raises(ValidationError, match="unknown network"):
        Topology.model_validate(s1["topology"])


def test_service_references_unknown_node(s1):
    s1["topology"]["services"]["orders"] = "missing"

    with pytest.raises(ValidationError, match="unknown node missing"):
        Topology.model_validate(s1["topology"])


@pytest.mark.parametrize(
    "service, dependency", [("missing", "orders"), ("http", "missing")]
)
def test_both_ends_of_dependency_must_exist(s1, service, dependency):
    s1["topology"]["depends_on"][service] = [dependency]

    with pytest.raises(ValidationError, match="unknown service missing"):
        Topology.model_validate(s1["topology"])


# Dev N01: kiểm tra ba địa chỉ dành riêng trong subnet /24 của mẫu.
@pytest.mark.parametrize("last", [0, 1, 255])
def test_interface_cannot_use_reserved_address(s1, last):
    s1["topology"]["nodes"]["api"]["app"] = f"10.42.20.{last}"
    with pytest.raises(ValidationError, match="reserved"):
        Topology.model_validate(s1["topology"])


def test_subnets_must_not_overlap(s1):
    # Dev N01: hai subnet có thể chồng lấn dù không có địa chỉ IP nào trùng.
    s1["topology"]["networks"]["other"] = "10.42.1.0/25"
    with pytest.raises(ValidationError, match="overlap"):
        Topology.model_validate(s1["topology"])


def test_interface_rejects_numeric_ip(s1):
    # Dev N01: số nguyên này có thể bị tự chuyển thành đúng IP API.
    s1["topology"]["nodes"]["api"]["app"] = int(IPv4Address("10.42.20.10"))
    with pytest.raises(ValidationError, match="textual IPv4"):
        Topology.model_validate(s1["topology"])


def test_network_rejects_numeric_cidr(s1):
    # Dev N01: không tự suy diễn một số nguyên thành subnet /32.
    s1["topology"]["networks"]["other"] = 1000
    with pytest.raises(ValidationError, match="textual IPv4"):
        Topology.model_validate(s1["topology"])
