# Dev N02: chạy cùng pytest ngay cả khi máy của Dev chưa có Docker.
import re
from pathlib import Path

import yaml

from app.parsers.yaml_loader import UniqueKeySafeLoader, yaml_loader
from app.schemas.contract import Contract

LAB = Path(__file__).resolve().parents[3] / "lab"


def test_compose_matches_s1_topology():
    # Dev N02: so từng bridge, gateway và IP tĩnh với đúng bản S1 đã qua schema.
    topology = Contract.model_validate(yaml_loader("S1")).topology
    spec = yaml.load(
        (LAB / "compose.yaml").read_text(encoding="utf-8"), Loader=UniqueKeySafeLoader
    )
    networks, services = spec["networks"], spec["services"]
    assert networks.keys() == topology.networks.keys()
    assert services.keys() == topology.nodes.keys()
    assert len(networks) == 5 and len(services) == 6
    assert sum(map(len, topology.nodes.values())) == 10
    for name, subnet in topology.networks.items():
        bridge = networks[name]
        assert bridge["driver"] == "bridge"
        assert bridge["internal"] is True
        assert bridge["ipam"]["config"] == [
            {"subnet": str(subnet), "gateway": str(subnet[1])}
        ]

    # Dev N02: chặn cấu hình đưa cổng ra host hoặc mất kiểm tra sẵn sàng.
    for node, interfaces in topology.nodes.items():
        service = services[node]
        assert not service.get("ports") and not service.get("network_mode")
        assert service["networks"] == {
            zone: {"ipv4_address": str(ip)} for zone, ip in interfaces.items()
        }
        if node in {"web", "api", "db"}:
            assert service["healthcheck"]["test"][0] in {"CMD", "CMD-SHELL"}


def test_images_match_offline_inventory():
    # Dev N02: bỏ qua dòng ghi chú # khi đọc danh sách image đã ghim.
    lines = (LAB / "images.txt").read_text(encoding="utf-8").splitlines()
    images = [line for line in lines if line and not line.startswith("#")]
    spec = yaml.load(
        (LAB / "compose.yaml").read_text(encoding="utf-8"), Loader=UniqueKeySafeLoader
    )
    assert len(images) == 2
    assert all(re.fullmatch(r".+@sha256:[0-9a-f]{64}", image) for image in images)
    assert sorted(images) == sorted(
        {item["image"] for item in spec["services"].values()}
    )
