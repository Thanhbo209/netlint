"""Synthetic Baseline and S1 subprocess for tests only. Performs no lab operations."""

import argparse
import json
import sys
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("case")
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    request = json.loads(args.manifest.read_text(encoding="utf-8"))
    directory = args.manifest.parent
    print("synthetic runner", file=sys.stderr, flush=True)
    if args.case == "timeout":
        time.sleep(30)
    if args.case == "invalid-json":
        print("log mixed with stdout")
    if args.case == "invalid-utf8":
        sys.stdout.buffer.write(b"\xff")
        return

    response = {
        key: request[key]
        for key in ("version", "run_id", "fixture", "revision", "sha", "fixture_sha256")
    }
    response["results"] = []
    for test_id in request["selected"]:
        expected = "ALLOW" if test_id in {"T1", "T2", "T3"} else "DENY"
        blocked = request["fixture"] == "S1" and test_id == "T3"
        actual = "DENY" if blocked else expected
        log = f"{test_id}.log"
        (directory / log).write_text("synthetic probe", encoding="utf-8")
        evidence = log
        if actual == "DENY":
            evidence = {
                "log": log,
                "listener_ready": True,
                "route_ok": True,
                "drop_delta": 1,
            }
        response["results"].append(
            {
                "id": test_id,
                "expected": expected,
                "actual": actual,
                "status": "PASS" if actual == expected else "FAIL",
                "ms": 10,
                "evidence": evidence,
            }
        )

    response["reset"] = {"verified": True, "evidence": "reset.log"}
    (directory / "reset.log").write_text("synthetic reset", encoding="utf-8")
    first = response["results"][0]
    if args.case == "wrong-id":
        response["run_id"] = "another-run"
    elif args.case == "reset-failed":
        response["reset"]["verified"] = False
    elif args.case == "missing-log":
        first["evidence"]["log"] = "absent.log"
    elif args.case == "empty-reset":
        (directory / "reset.log").write_bytes(b"")
    elif args.case == "outside":
        response["reset"]["evidence"] = "../outside.log"
    elif args.case == "self-reference":
        response["reset"]["evidence"] = "request.json"
    elif args.case in {"route_ok", "listener_ready", "drop_delta"}:
        first["evidence"][args.case] = False
    elif args.case == "no-drops":
        first["evidence"]["drop_delta"] = 0

    print(json.dumps(response))
    if args.case == "nonzero":
        sys.exit(2)


if __name__ == "__main__":
    main()
