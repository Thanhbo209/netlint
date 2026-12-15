# Dev N03: chỉ thao tác trong sáu namespace Compose của mô hình lab1.
"""Apply the reviewed S1 baseline on an existing local Netlint Docker lab."""

import contextlib
import hashlib
import json
import os
import subprocess
import sys

import verify
import yaml

S1 = verify.TOPOLOGY.parent
# Dev N03: giới hạn đầu vào của tiến trình đặc quyền vào bộ S1 đã duyệt.
# Nếu đổi fixture phải đối chiếu lại cả đường đi, cổng TCP và chính sách.
SHA = {
    "baseline": "186d41b0a91b7e430d90b293d4cff150d1479e9338e72f731839715a7e35f6d7",
    "candidate": "ab9f449963612abe81bc091600195618aaca909309a59eef1fa88413270f9a78",
    "policies": "4ac1ab08f5c9ee73fb6e5cd5a6fa8d42f61b89e6fca26af516baec48274d78bd",
    "test-cases": "eeac82bd8b9a62924fb5d01be155be67e3857e8c8b234ab305f8fd939dd2813a",
    "topology": "e46247feff797cb1e9ba02ffe3050bcbe7a5de89f70e8d81389e774bcab6cae3",
}


def fixture():
    # Dev N03: chuẩn hóa CRLF của bản checkout Windows trước khi kiểm SHA-256.
    docs = {}
    for name, digest in SHA.items():
        raw = (S1 / f"{name}.yaml").read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"S1/{name}.yaml: unreviewed SHA-256")
        docs[name] = yaml.safe_load(raw)
    return docs


def flows(docs):
    # Dev N03: cùng ID, nguồn và đích với hợp đồng v1 của Dev.
    tests = docs["test-cases"]["tests"]
    return {
        tid: docs["policies"]["flows"][test["policy"]] for tid, test in tests.items()
    }


def address(docs, node):
    (ip,) = docs["topology"]["nodes"][node].values()
    return ip


def routes(docs):
    # Dev N03: chỉ đặt tuyến cụ thể giữa các subnet S1, giữ nguyên default route.
    topology = docs["topology"]
    nodes, networks = topology["nodes"], topology["networks"]
    for route in docs["baseline"]["routes"].values():
        for zone in route["dst"]:
            yield route["node"], networks[zone], route["via"]
    for node in ("client", "web", "api", "db"):
        (local,) = nodes[node]
        gateway = nodes["r1" if local == "edge" else "fw"][local]
        for zone in ("edge", "dmz", "app", "data"):
            if zone != local:
                yield node, networks[zone], gateway


def ruleset(docs, revision):
    # Dev N03: thay nguyên tử riêng bảng Netlint, không flush các bảng của Docker.
    snapshot = docs[{"b1": "baseline", "c1": "candidate"}[revision]]
    allowed = list(snapshot["allow"].values())
    lines = [
        "add table ip netlint_s1",
        "delete table ip netlint_s1",
        "table ip netlint_s1 {",
        " chain forward {",
        "  type filter hook forward priority filter; policy drop;",
        "  ct direction reply ct state established,related accept",
    ]
    # Dev N03: đếm riêng cả luồng cấm, chỉ cho chiều trả lời của kết nối có trạng thái.
    for tid, flow in flows(docs).items():
        src, dst, port = flow["src"], flow["dst"], flow["port"]
        verdict = "accept" if [src, dst, "tcp", port] in allowed else "drop"
        lines.append(
            f"  ip saddr {address(docs, src)} ip daddr {address(docs, dst)} "
            f'tcp dport {port} counter {verdict} comment "{tid}"'
        )
    return "\n".join([*lines, " }", "}", ""])


class Lab:
    def __init__(self, docs, namespaces, containers):
        self.docs = docs
        self.namespaces = namespaces
        self.containers = containers

    def run(self, node, *argv, stdin=None):
        # Dev N03: fd cố định tránh dùng nhầm PID khi Docker tái khởi động.
        fd = self.namespaces[node]
        result = subprocess.run(
            ["nsenter", f"--net=/proc/self/fd/{fd}", "--", *argv],
            check=False,
            pass_fds=(fd,),
            input=stdin,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode:
            raise RuntimeError(f"{node} {argv[0]}: {result.stderr.strip()[:350]}")
        return result.stdout.strip()

    def apply(self, revision):
        # Dev N03: không cho phép nạp rule vào r1, host hoặc namespace tùy ý.
        self.run("fw", "nft", "-f", "-", stdin=ruleset(self.docs, revision))
        print(f"fw applied {revision}", file=sys.stderr)

    def configure(self):
        # Dev N03: cài chính sách trước khi bật chuyển tiếp trong r1 và fw.
        self.apply("b1")
        for node, subnet, via in routes(self.docs):
            self.run(node, "ip", "-4", "route", "replace", subnet, "via", via)
        for node in ("fw", "r1"):
            self.run(node, "sysctl", "-qw", "net.ipv4.ip_forward=1")
        self.check_paths()

    def check_paths(self):
        # Dev N03: tra cứu FIB cho cả hai chiều, gồm cả R1 và R2.
        for node, subnet, via in routes(self.docs):
            zone = next(
                z for z, n in self.docs["topology"]["networks"].items() if n == subnet
            )
            target = next(
                ip
                for name, links in self.docs["topology"]["nodes"].items()
                if name not in ("r1", "fw")
                for z, ip in links.items()
                if z == zone
            )
            (path,) = json.loads(
                self.run(node, "ip", "-j", "-4", "route", "get", target)
            )
            if path.get("gateway") != via or not path.get("dev"):
                raise RuntimeError(f"{node}: wrong route to {target}")
            print(
                f"route {node} -> {target} via {via} dev {path['dev']}", file=sys.stderr
            )

    def counter(self, tid):
        # Dev N03: đọc đồng thời bộ đếm và hành động thực của đúng luật.
        data = json.loads(
            self.run("fw", "nft", "-j", "list", "chain", "ip", "netlint_s1", "forward")
        )
        (rule,) = [
            row["rule"]
            for row in data["nftables"]
            if row.get("rule", {}).get("comment") == tid
        ]
        (count,) = [
            entry["counter"]["packets"] for entry in rule["expr"] if "counter" in entry
        ]
        (verdict,) = [
            key for entry in rule["expr"] for key in entry if key in ("drop", "accept")
        ]
        return count, verdict

    def listener(self, node):
        # Dev N03: kiểm tra trực tiếp trong container đích, độc lập với đường qua fw.
        ip = address(self.docs, node)
        if node == "db":
            verify.docker(
                "exec",
                self.containers[node],
                "pg_isready",
                "-t",
                "2",
                "-h",
                ip,
                "-p",
                "5432",
                "-U",
                "postgres",
            )
        else:
            port = 80 if node == "web" else 8000
            body = verify.docker(
                "exec",
                self.containers[node],
                "wget",
                "-T",
                "2",
                "-qO-",
                f"http://{ip}:{port}/health",
            )
            if body != node:
                raise RuntimeError(f"{node}: health check failed")


@contextlib.contextmanager
def open_lab(docs):
    # Dev N03: ràng buộc Docker cục bộ, không dùng PID của daemon từ xa.
    if sys.platform != "linux" or os.geteuid() != 0:
        raise RuntimeError("Run as root inside the Linux lab VM")
    import fcntl

    if (
        os.getenv("DOCKER_CONTEXT")
        or os.getenv("DOCKER_HOST", "unix:///var/run/docker.sock")
        != "unix:///var/run/docker.sock"
    ):
        raise RuntimeError("Local Docker socket required")
    os.environ["DOCKER_HOST"] = "unix:///var/run/docker.sock"
    with contextlib.ExitStack() as stack:
        # Dev N03: một lượt duy nhất, giữ khóa tới khi kiểm tra reset hoàn tất.
        lock = stack.enter_context(open("/run/netlint-s1.lock", "a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with contextlib.redirect_stdout(sys.stderr):
            verify.verify()
        handles, containers = {}, {}
        seen = {os.stat(p).st_ino for p in ("/proc/1/ns/net", "/proc/self/ns/net")}
        ids = verify.docker(*verify.COMPOSE, "ps", "-q").splitlines()
        if len(ids) != 6:
            raise RuntimeError("Expected six S1 containers")
        for info in json.loads(verify.docker("inspect", *ids)):
            labels = info["Config"]["Labels"]
            node = labels["com.docker.compose.service"]
            state = info["State"]
            if (
                labels["com.docker.compose.project"] != "netlint-lab"
                or not state["Running"]
                or state["Pid"] <= 1
                or info["HostConfig"]["NetworkMode"] == "host"
            ):
                raise RuntimeError(f"{node}: unexpected container")
            fd = os.open(f"/proc/{state['Pid']}/ns/net", os.O_RDONLY)
            stack.callback(os.close, fd)
            inode = os.fstat(fd).st_ino
            if inode in seen:
                raise RuntimeError("Refusing host or shared network namespace")
            seen.add(inode)
            handles[node], containers[node] = fd, info["Id"]
        if handles.keys() != docs["topology"]["nodes"].keys():
            raise RuntimeError("Unexpected S1 namespace inventory")
        lab = Lab(docs, handles, containers)
        # Dev N03: xác minh IP bên trong từng fd trước mọi thay đổi, kể cả khi PID đổi.
        for node, expected in docs["topology"]["nodes"].items():
            links = json.loads(lab.run(node, "ip", "-j", "-4", "addr", "show"))
            actual = {
                a["local"]
                for link in links
                for a in link["addr_info"]
                if a["scope"] == "global"
            }
            if actual != set(expected.values()):
                raise RuntimeError(f"{node}: unexpected namespace addresses")
        yield lab


if __name__ == "__main__":
    # Dev N03: chạy lại lệnh này để phục hồi cấu hình b1 sau sự cố.
    with open_lab(fixture()) as lab:
        lab.configure()
    print("N03 baseline configured. Verify all six flows with runner.py.")
