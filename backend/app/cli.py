"""Run a full lab validation or an isolated S1 diagnostic."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from pydantic import TypeAdapter
from yaml import YAMLError

from app.engines.diff import keyed_diff
from app.engines.impact import ImpactMappingError, analyze_impact
from app.integrations.execution import (
    RUNS_DIR,
    RunnerExecutionError,
    execute_runner,
    write_json_atomic,
)
from app.integrations.runner import RunnerFixture
from app.parsers.yaml_loader import BACKEND_DIR
from app.schemas.contract import Contract
from app.schemas.manifest import RunnerManifest
from app.schemas.result import ProbeResult, RunId, ValidationResult

INPUT_ERRORS = (OSError, ValueError, TypeError, YAMLError, subprocess.SubprocessError)


def _prepare(args: argparse.Namespace) -> tuple[RunnerFixture, RunnerManifest]:
    sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=BACKEND_DIR, text=True, timeout=10
    ).strip()
    fixture = RunnerFixture.load(args.dir, sha=sha)
    if args.mode == "diagnostic":
        request = fixture.build_manifest(
            mode="diagnostic", selected=["T3"], run_id=args.run_id
        )
    else:
        # The first lab milestone requires all six probes, even for an empty diff.
        request = fixture.build_manifest(run_id=args.run_id)
        if set(request.selected) != {"T1", "T2", "T3", "T4", "T5", "T6"}:
            raise ValueError("the v1 full lab run requires T1 through T6")
    return fixture, request


def _error_rows(contract: Contract) -> list[ProbeResult]:
    return [
        ProbeResult(
            id=key,
            expected=contract.policies.flows[probe.policy].expect,
            status="ERROR",
            actual=None,
            ms=None,
            evidence=None,
        )
        for key, probe in contract.test_cases.tests.items()
    ]


def _validate(args: argparse.Namespace) -> int:
    run_id = TypeAdapter(RunId).validate_python(args.run_id)
    directory = args.runs_dir.resolve() / run_id
    try:
        fixture, request = _prepare(args)
    except INPUT_ERRORS as exc:
        # Reserve a fresh ID even for invalid input. Never modify an earlier run.
        directory.mkdir(parents=True, exist_ok=False)
        write_json_atomic(
            directory / "error.json",
            {"run_id": run_id, "code": 2, "field": "input", "message": str(exc)},
        )
        raise

    contract = fixture.contract
    changes = keyed_diff(contract.baseline, contract.candidate)
    reason = f"Full probe catalog for {fixture.name}"
    try:
        impact = analyze_impact(contract, changes)
    except ImpactMappingError as exc:
        impact = []
        reason = f"Full coverage required, impact mapping incomplete ({exc})"

    if impact:
        path = max((entry["path"] for entry in impact), key=len)
        hosts = [contract.topology.services[node].upper() for node in path[2:]]
        if hosts:
            print("Potential service impact", " -> ".join(hosts), file=sys.stderr)

    try:
        reply = execute_runner(
            fixture,
            request,
            command=args.runner,
            runs_dir=args.runs_dir,
            protocol=args.runner_protocol,
        )
    except RunnerExecutionError as exc:
        if request.mode == "diagnostic":
            raise
        rows = _error_rows(contract)
        gate, code, reason = "ERROR", 2, str(exc)
    else:
        rows = reply.results
        failed = any(row.status == "FAIL" for row in rows)
        if request.mode == "diagnostic":
            # A diagnostic exit describes T3 alone and never creates a gate.
            print(reply.model_dump_json(indent=2))
            return int(failed)
        gate, code = ("FAIL", 1) if failed else ("PASS", 0)

    result = ValidationResult(
        version=request.version,
        run_id=run_id,
        revision=request.revision,
        base=contract.baseline.revision,
        mode="full",
        reason=reason,
        selected=request.selected,
        diff=changes,
        impact=impact,
        static_checks=[
            {"id": "contract", "status": "PASS", "evidence": "request.json"}
        ],
        results=rows,
        gate=gate,
        exit_code=code,
    )
    result.check_contract(contract)
    write_json_atomic(
        directory / "validation-result.json", result.model_dump(mode="json")
    )
    print(result.model_dump_json(indent=2))
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="netlint")
    commands = parser.add_subparsers(required=True)
    validate = commands.add_parser("validate", help="run a v1 fixture in the lab")
    validate.add_argument(
        "--dir",
        type=Path,
        default=BACKEND_DIR / "contracts/v1/examples/S1",
        help="trusted fixture directory (default S1)",
    )
    validate.add_argument(
        "--mode",
        choices=["full", "auto", "diagnostic"],
        default="full",
        help="auto uses full coverage, diagnostic runs S1 T3 only",
    )
    validate.add_argument("--run-id", default=uuid4().hex)
    validate.add_argument("--runs-dir", type=Path, default=RUNS_DIR)
    validate.add_argument(
        "--runner-protocol",
        choices=["v1", "n03"],
        default="v1",
        help="v1 passes a manifest file (default), n03 passes one JSON argument",
    )
    validate.add_argument(
        "--runner",
        nargs=argparse.REMAINDER,
        default=[],
        help="trusted runner command and arguments, must come last",
    )
    args = parser.parse_args(argv)
    try:
        return _validate(args)
    except INPUT_ERRORS as exc:
        print(
            json.dumps({"run_id": args.run_id, "code": 2, "message": str(exc)}),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
