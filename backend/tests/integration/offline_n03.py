"""Test child process. Run the actual N03 entry point against an in-memory lab."""

import importlib
import json
import runpy
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch


class OfflineLab:
    """Simulate TCP observations from the fixture's allow rules and inject faults."""

    def __init__(self, docs, fault):
        self.docs = docs
        self.fault = fault
        self.stage = "baseline"
        self.counters = {}

    def configure(self):
        self.stage = "baseline"

    def apply(self, revision):
        self.stage = {"c1": "candidate", "b1": "reset"}[revision]
        self.counters.clear()

    def check_paths(self):
        if self.fault == "reset-path":
            raise RuntimeError("synthetic reset path failure")

    def listener(self, destination):
        if self.fault == "baseline-listener" and self.stage == "baseline":
            raise RuntimeError("synthetic baseline listener failure")

    def counter(self, tid):
        self.tid = tid
        policy = self.docs["test-cases"]["tests"][tid]["policy"]
        self.flow = self.docs["policies"]["flows"][policy]
        key = [self.flow[field] for field in ("src", "dst", "proto", "port")]
        snapshot = "candidate" if self.stage == "candidate" else "baseline"
        self.allowed = key in self.docs[snapshot]["allow"].values()
        if self.fault == "reset-t3" and self.stage == "reset" and tid == "T3":
            self.allowed = False
        return self.counters.get(tid, 0), "accept" if self.allowed else "drop"

    def run(self, source, *args):
        src, dst, port, timeout = args[-4:]
        nodes = self.docs["topology"]["nodes"]
        assert source == self.flow["src"]
        assert src in nodes[source].values()
        assert dst in nodes[self.flow["dst"]].values()
        assert int(port) == self.flow["port"]
        assert int(timeout) == self.docs["test-cases"]["timeout_ms"]
        stale = (
            self.fault == "stale-counter"
            and self.stage == "candidate"
            and self.tid == "T3"
        )
        if not stale:
            self.counters[self.tid] = self.counters.get(self.tid, 0) + 2
        outcome, ms = ("connected", 0.2) if self.allowed else ("timeout", 1501.73)
        return json.dumps([outcome, ms, 45231])


def main():
    lab_path, fault, manifest = sys.argv[1:]
    print("Offline N03 test with synthetic measurements", file=sys.stderr)
    sys.path.insert(0, lab_path)
    sys.argv = ["runner.py", manifest]
    with patch(
        "subprocess.Popen", side_effect=AssertionError("unexpected lab command")
    ):
        network = importlib.import_module("init_net")
        with patch.object(
            network, "open_lab", lambda docs: nullcontext(OfflineLab(docs, fault))
        ):
            runpy.run_path(str(Path(lab_path) / "runner.py"), run_name="__main__")


if __name__ == "__main__":
    main()
