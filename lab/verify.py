# Dev N02: xác minh lab đang chạy, không tự dựng, gỡ hay đổi cấu hình.
"""Read-only N02 checks for a running Compose lab. Run after 'up -d --wait'."""

import json
import re
import subprocess
import sys
from ipaddress import IPv4Network
from pathlib import Path

import yaml

LAB = Path(__file__).resolve().parent
TOPOLOGY = LAB.parent / "backend/contracts/v1/examples/S1/topology.yaml"
COMPOSE = ("compose", "-f", str(LAB / "compose.yaml"))


def docker(*args):
    # Dev N02: giới hạn thời gian đợi từng lệnh để phát hiện daemon bị treo.
    return subprocess.check_output(["docker", *args], text=True, timeout=15).strip()


def verify_listener(node, cid, ip, state):
    # Dev N03: --no-recreate giữ Web/API N02 cũ không có State.Health.
    # Luôn đo trực tiếp. Không bỏ qua trạng thái unhealthy hoặc starting của Docker.
    if state.get("Running") is not True:
        raise ValueError(f"{node}: container not running")
    if "Health" in state:
        health = state["Health"]
        status = health.get("Status") if isinstance(health, dict) else None
        if status != "healthy":
            raise ValueError(f"{node}: Docker health={status!r}, expected healthy")
    else:
        print(f"INFO {node}: no Docker healthcheck, checking listener directly")

    # Dev N03: timeout, sai nội dung hoặc pg_isready khác 0 đều chặn lượt đo.
    if node == "db":
        probe = ("pg_isready", "-t", "2", "-h", ip, "-p", "5432", "-U", "postgres")
        print(docker("exec", cid, *probe))
        return
    port = {"web": 80, "api": 8000}[node]
    url = f"http://{ip}:{port}/health"
    body = docker("exec", cid, "wget", "-T", "2", "-qO-", url)
    if body != node:
        raise ValueError(f"{url}: expected {node}, got {body!r}")
    print(f"OK GET {url} -> {body}")


def verify():
    # Dev N02: lấy danh sách node và subnet từ bản S1 mà backend đang dùng.
    topology = yaml.safe_load(TOPOLOGY.read_text(encoding="utf-8"))
    spec = json.loads(docker(*COMPOSE, "config", "--format", "json"))
    if spec["services"].keys() != topology["nodes"].keys():
        raise ValueError("Compose services differ from topology.yaml")
    if spec["networks"].keys() != topology["networks"].keys():
        raise ValueError("Compose networks differ from topology.yaml")

    # Dev N02: đối chiếu IPAM thực tế, gồm cả địa chỉ đầu dành cho bridge.
    subnets = {}
    for zone, cidr in topology["networks"].items():
        subnet = subnets[zone] = IPv4Network(cidr)
        name = spec["networks"][zone]["name"]
        net = json.loads(docker("network", "inspect", name))[0]
        if not net["Internal"] or net["Driver"] != "bridge":
            raise ValueError(f"{name}: expected an internal bridge")
        cfg = net["IPAM"]["Config"]
        if (
            len(cfg) != 1
            or cfg[0]["Subnet"] != cidr
            or cfg[0]["Gateway"] != str(subnet[1])
        ):
            raise ValueError(f"{name}: wrong subnet or gateway")
        print(f"OK {zone} {cidr} internal gateway {subnet[1]}")

    for node, interfaces in topology["nodes"].items():
        # Dev N02: cổng nội bộ của DB được phép tồn tại, cấm ánh xạ ra host.
        cid = docker(*COMPOSE, "ps", "-q", node)
        if not cid:
            raise ValueError(f"{node}: not running")
        info = json.loads(docker("inspect", cid))[0]
        ports = info["NetworkSettings"]["Ports"] or {}
        if info["HostConfig"]["PortBindings"] or any(ports.values()):
            raise ValueError(f"{node}: port published to host")
        links = info["NetworkSettings"]["Networks"]
        expected = {spec["networks"][n]["name"]: ip for n, ip in interfaces.items()}
        if {n: link["IPAddress"] for n, link in links.items()} != expected:
            raise ValueError(f"{node}: network attachments differ from topology.yaml")

        # Dev N02: đối chiếu thêm IP trong namespace vì metadata Docker có thể cũ.
        output = docker("exec", cid, "ip", "-4", "addr", "show")
        actual = set(re.findall(r"\binet ([0-9.]+/\d+)", output)) - {"127.0.0.1/8"}
        wanted = {f"{ip}/{subnets[n].prefixlen}" for n, ip in interfaces.items()}
        if actual != wanted:
            raise ValueError(f"{node}: found {actual}, expected {wanted}")
        print(f"OK {node} {', '.join(sorted(actual))}")

        # Dev N03: dùng trạng thái container đang chạy, không suy ra từ YAML mới.
        if node in ("web", "api", "db"):
            verify_listener(node, cid, next(iter(interfaces.values())), info["State"])
    print(
        "N02 PASS | internal bridges, IPv4, no published ports, listeners | T1-T6 not run"
    )


if __name__ == "__main__":
    # Dev N02: trả mã khác 0 nếu không đủ dữ liệu để kết luận lab sẵn sàng.
    try:
        verify()
    except (
        OSError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
        yaml.YAMLError,
    ) as exc:
        sys.exit(f"N02 ERROR: {exc}")
