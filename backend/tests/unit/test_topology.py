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
