# Dev N03/N04: runner v1 cho S1, chỉ nhận manifest qua argv, không nhận lệnh hay IP.
"""Run the reviewed TCP flows in the Linux Netlint lab and restore b1."""

import json
import re
import signal
import sys

from init_net import SHA, address, fixture, flows, open_lab

# Dev N04: chỉ tiến trình độc lập của runner được quản lý tín hiệu và đồng hồ.
MANAGE_SIGNALS = __name__ == "__main__" and sys.platform == "linux"


def unique(pairs):
    # Dev N04: json.loads mặc định giữ khóa cuối, dễ che mất revision hoặc selected.
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate manifest key")
    return dict(pairs)


def parse_manifest(raw, docs):
    if len(raw) > 4096:
        raise ValueError("Manifest too large")
    item = json.loads(raw, object_pairs_hook=unique)
    required = {"version", "run_id", "fixture", "revision", "selected", "timeout_ms"}
    if not isinstance(item, dict) or set(item) not in (required, required | {"sha256"}):
        raise ValueError("Invalid manifest fields")
    if item["version"] != "1.0" or item["fixture"] != "S1":
        raise ValueError("Expected S1 v1.0")
    if not isinstance(item["run_id"], str) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,64}", item["run_id"]
    ):
        raise ValueError("Invalid run_id")
    if item["revision"] not in ("b1", "c1"):
        raise ValueError("Unknown revision")
    revision = "baseline" if item["revision"] == "b1" else "candidate"
    if item.get("sha256", SHA[revision]) != SHA[revision]:
        raise ValueError("Wrong revision SHA-256")
    tests = docs["test-cases"]["tests"]
    ids = item["selected"]
    if (
        not isinstance(ids, list)
        or not ids
        or any(not isinstance(k, str) or k not in tests for k in ids)
        or len(ids) != len(set(ids))
    ):
        raise ValueError("Invalid or duplicate selected IDs")
    if (
        type(item["timeout_ms"]) is not int
        or item["timeout_ms"] != docs["test-cases"]["timeout_ms"]
    ):
        raise ValueError("S1 requires timeout_ms=1500")
    return item


# Dev N04: Python chạy trong namespace nguồn, bind IP thật, không cần cài thêm vào image.
# Mã chương trình này cố định. Địa chỉ và port chỉ đến từ bộ YAML đã kiểm SHA.
CONNECT = """
import json, socket, sys, time
src, dst, port, timeout_ms = sys.argv[1:]
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
    sock.bind((src, 0))
    sock.settimeout(int(timeout_ms) / 1000)
    start = time.monotonic()
    try:
        sock.connect((dst, int(port)))
        result = "connected"
    except TimeoutError:
        result = "timeout"
    ms = round(1000 * (time.monotonic() - start), 3)
    print(json.dumps([result, ms, sock.getsockname()[1]]))
"""


def probe(lab, tid):
    # Dev N03: timeout chỉ là DENY khi listener còn sống và bộ đếm drop tăng.
    flow = flows(lab.docs)[tid]
    src, dst, port = flow["src"], flow["dst"], flow["port"]
    src_ip, dst_ip = address(lab.docs, src), address(lab.docs, dst)
    lab.listener(dst)
    before, action = lab.counter(tid)
    outcome, ms, sport = json.loads(
        lab.run(
            src,
            sys.executable,
            "-I",
            "-c",
            CONNECT,
            src_ip,
            dst_ip,
            str(port),
            str(lab.docs["test-cases"]["timeout_ms"]),
        )
    )
    after, final_action = lab.counter(tid)
    if action != final_action or after <= before:
        raise RuntimeError(f"{tid}: no reliable fw evidence")
    if outcome == "timeout" and action == "drop":
        lab.listener(dst)
        actual = "DENY"
    elif outcome == "connected" and action == "accept":
        actual = "ALLOW"
    else:
        raise RuntimeError(f"{tid}: TCP {outcome} inconsistent with fw {action}")
    evidence = {
        "src": src_ip,
        "sport": sport,
        "dst": dst_ip,
        "port": port,
        "listener": "ready",
        "tcp": outcome,
        "fw": action,
        "packets_before": before,
        "packets_after": after,
    }
    return {
        "id": tid,
        "expected": flow["expect"],
        "actual": actual,
        "status": "PASS" if actual == flow["expect"] else "FAIL",
        "ms": ms,
        "evidence": evidence,
    }


def measure(lab, ids, stage):
    rows = []
    for tid in ids:
        row = probe(lab, tid)
        print(
            stage, json.dumps(row, separators=(",", ":")), file=sys.stderr, flush=True
        )
        rows.append(row)
    return rows


def check_baseline(lab, stage):
    # Dev N03: baseline chỉ đạt sau khi kiểm đủ sáu luồng, kể cả T5 và T6.
    rows = measure(lab, flows(lab.docs), stage)
    if any(row["status"] != "PASS" for row in rows):
        raise RuntimeError(f"{stage}: baseline mismatch")
    return rows


def execute(lab, item):
    # Dev N04: lỗi khôi phục ưu tiên hơn kết quả candidate, kể cả khi T3 đạt.
    lab.configure()
    baseline = check_baseline(lab, "baseline")
    if item["revision"] == "b1":
        # Dev N04: trả theo thứ tự ID của manifest cho cả hai revision.
        by_id = {row["id"]: row for row in baseline}
        return [by_id[tid] for tid in item["selected"]]
    try:
        lab.apply("c1")
        return measure(lab, item["selected"], "candidate")
    finally:
        if MANAGE_SIGNALS:
            # Dev N04: dành tối đa 20 giây cuối cho reset khi gần hết 90 giây.
            # Không để lần Ctrl+C thứ hai làm gián đoạn khôi phục.
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            signal.alarm(20)
        try:
            lab.apply("b1")
            lab.check_paths()
            check_baseline(lab, "reset")
        except Exception as exc:
            raise RuntimeError(f"Baseline reset failed: {exc}") from exc
        finally:
            if MANAGE_SIGNALS:
                signal.alarm(0)


def interrupted(signum, frame):
    raise RuntimeError(f"Run interrupted ({signum})")


def main(argv):
    # Dev N04: runner exit 0 khi phép đo hợp lệ, kể cả vi phạm. Gate do CLI quyết định.
    item = None
    try:
        if len(argv) != 1:
            raise ValueError("Pass one JSON manifest argument")
        docs = fixture()
        item = parse_manifest(argv[0], docs)
        if MANAGE_SIGNALS:
            for sig in (signal.SIGALRM, signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, interrupted)
            signal.alarm(66)
        with open_lab(docs) as lab:
            results = execute(lab, item)
        response = {key: item[key] for key in ("version", "run_id", "revision")}
        print(json.dumps({**response, "results": results}, separators=(",", ":")))
        return 0
    except Exception as exc:  # noqa: BLE001
        # Dev N04: stdout là một object duy nhất, tách log ra stderr.
        # Tại ranh giới tiến trình, mọi ngoại lệ đều phải ra mã 2 thay vì 1 (FAIL).
        error = {
            "code": "LAB_ERROR" if item else "BAD_MANIFEST",
            "message": str(exc)[:500],
            "field": "runner" if item else "manifest",
            "run_id": item["run_id"] if item else None,
        }
        print(json.dumps(error), file=sys.stderr)
        print(json.dumps(error))
        return 2
    finally:
        if MANAGE_SIGNALS:
            signal.alarm(0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
