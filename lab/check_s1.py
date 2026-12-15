# Dev N03: CLI nghiệm thu mạng độc lập cho đến khi Dev ghép lệnh validate D04.
"""Check the network part of b1 or c1. This is not the deployment gate."""

import json
import math
import subprocess
import sys
import uuid
from pathlib import Path

from init_net import SHA, address, fixture, flows

RUNNER = Path(__file__).with_name("runner.py")


def check(response, manifest, docs):
    # Dev N04: từ chối sai lượt, thiếu ID, status mâu thuẫn hoặc thiếu bằng chứng.
    policies = flows(docs)
    for key in ("version", "revision", "run_id"):
        if response[key] != manifest[key]:
            raise ValueError(f"Wrong {key}")
    rows = response["results"]
    if [row["id"] for row in rows] != manifest["selected"]:
        raise ValueError("Unexpected results")
    for row in rows:
        actual = row["actual"]
        flow = policies[row["id"]]
        expected = flow["expect"]
        evidence = row["evidence"]
        # Dev N03: ràng buộc chứng cứ với đúng cặp IP và cổng của từng T1–T6.
        if (
            actual not in ("ALLOW", "DENY")
            or type(row["ms"]) not in (int, float)
            or not math.isfinite(row["ms"])
            or row["ms"] < 0
            or row["expected"] != expected
            or row["status"] != ("PASS" if actual == expected else "FAIL")
            or evidence["src"] != address(docs, flow["src"])
            or evidence["dst"] != address(docs, flow["dst"])
            or evidence["port"] != flow["port"]
            or evidence["tcp"] != ("connected" if actual == "ALLOW" else "timeout")
            or evidence["listener"] != "ready"
            or evidence["fw"] != ("accept" if actual == "ALLOW" else "drop")
            or type(evidence["packets_before"]) is not int
            or type(evidence["packets_after"]) is not int
            or evidence["packets_before"] < 0
            or evidence["packets_after"] <= evidence["packets_before"]
        ):
            raise ValueError(f"Invalid measurement {row['id']}")
    return int(any(row["status"] == "FAIL" for row in rows))


def main(argv):
    # Dev N03: hai revision cố định, không nhận đường dẫn hoặc lệnh từ người dùng.
    run_id = "n03-" + uuid.uuid4().hex
    try:
        if argv not in (["b1"], ["c1"]):
            raise ValueError("Usage: python3 check_s1.py b1|c1")
        docs = fixture()
        policies = flows(docs)
        manifest = {
            "version": "1.0",
            "fixture": "S1",
            "revision": argv[0],
            "run_id": run_id,
            "sha256": SHA["baseline" if argv[0] == "b1" else "candidate"],
            "selected": list(policies),
            "timeout_ms": docs["test-cases"]["timeout_ms"],
        }
        print("manifest", json.dumps(manifest, separators=(",", ":")), file=sys.stderr)
        if not RUNNER.is_file():
            raise FileNotFoundError("Missing runner.py")
        proc = subprocess.run(
            [sys.executable, str(RUNNER), json.dumps(manifest)],
            stdout=subprocess.PIPE,
            text=True,
            timeout=90,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Runner exit {proc.returncode}")
        output = json.loads(proc.stdout)
        code = check(output, manifest, docs)
        print(json.dumps(output, separators=(",", ":")))
        return code
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        print(
            json.dumps(
                {
                    "code": "LAB_ERROR",
                    "field": "runner",
                    "message": str(exc),
                    "run_id": run_id,
                }
            )
        )
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
