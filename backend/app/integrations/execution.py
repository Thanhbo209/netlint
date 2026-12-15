"""Run a trusted lab command and retain the evidence for one Netlint request."""

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from yaml import YAMLError

from app.integrations.network_adapter import (
    build_network_manifest,
    parse_network_response,
    verify_network_recovery,
)
from app.integrations.runner import RunnerError, RunnerFixture
from app.parsers.yaml_loader import BACKEND_DIR
from app.schemas.manifest import ResetEvidence, RunnerManifest, RunnerResponse

RUN_TIMEOUT_SECONDS = 90
RUNS_DIR = BACKEND_DIR / "runs"


class RunnerExecutionError(RunnerError):
    """The caller owns this new run directory and can publish an ERROR report."""


def write_json_atomic(path: Path, data: dict) -> None:
    """Publish a complete UTF-8 JSON document on the same filesystem."""
    payload = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload.encode("utf-8"))
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _check_log(directory: Path, reference: object, label: str) -> None:
    if (
        not isinstance(reference, str)
        or not reference.strip()
        or Path(reference).anchor
    ):
        raise RunnerError(f"{label}: expected a relative evidence log path")
    log = (directory / reference).resolve()
    if not log.is_relative_to(directory) or log.name.lower() in {
        "request.json",
        "stdout.log",
        "stderr.log",
        "response.json",
        "error.json",
    }:
        raise RunnerError(f"{label}: invalid evidence path {reference!r}")
    if not log.is_file() or not log.stat().st_size:
        raise RunnerError(f"{label}: missing or empty evidence log {reference!r}")


def _check_evidence(directory: Path, response: RunnerResponse) -> None:
    _check_log(directory, response.reset.evidence, "reset")
    for row in response.results:
        details = row.evidence if isinstance(row.evidence, dict) else {}
        log = details.get("log") if details else row.evidence
        _check_log(directory, log, row.id)
        if row.actual == "DENY":
            # An unavailable listener or a lost route can also cause a timeout.
            delta = details.get("drop_delta")
            if (
                details.get("listener_ready") is not True
                or details.get("route_ok") is not True
                or type(delta) is not int
                or delta <= 0
            ):
                raise RunnerError(f"{row.id}: insufficient evidence for DENY")


def execute_runner(
    fixture: RunnerFixture,
    request: RunnerManifest,
    *,
    command: Sequence[str],
    runs_dir: Path = RUNS_DIR,
    protocol: Literal["v1", "n03"] = "v1",
) -> RunnerResponse:
    """Return verified measurements, including FAIL rows. Leave the gate to the CLI."""
    # Revalidate mutable fields before using the run ID or launching a process.
    request = fixture.parse_manifest(request.model_dump_json())
    directory = runs_dir.resolve() / request.run_id
    try:
        directory.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise RunnerError(f"run already exists: {request.run_id}") from exc
    except OSError as exc:
        raise RunnerError(f"cannot create run directory: {exc}") from exc

    manifest = directory / "request.json"
    stdout = directory / "stdout.log"
    returncode = None
    try:
        write_json_atomic(manifest, request.model_dump(mode="json"))
        if isinstance(command, (str, bytes)) or not command:
            raise RunnerError(
                "missing runner command, supply --runner and its arguments"
            )
        if protocol == "n03":
            argument = build_network_manifest(fixture, request)
            write_json_atomic(directory / "network-request.json", json.loads(argument))
            argv = [*command, argument]
        elif protocol == "v1":
            argv = [*command, "--manifest", str(manifest)]
        else:
            raise RunnerError(f"unknown runner protocol: {protocol}")

        # Stream to disk so even a timeout leaves the runner's partial logs.
        with stdout.open("xb") as out, (directory / "stderr.log").open("xb") as err:
            process = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                timeout=RUN_TIMEOUT_SECONDS,
                check=False,
                shell=False,
            )
        returncode = process.returncode
        if returncode != 0:
            raise RunnerError(f"runner exited with code {returncode}")
        output = stdout.read_text(encoding="utf-8")
        if protocol == "n03":
            network_reply = parse_network_response(fixture, request, output)
            write_json_atomic(
                directory / "network-response.json",
                network_reply.model_dump(mode="json"),
            )
            recovery = verify_network_recovery(
                fixture.contract,
                network_reply,
                (directory / "stderr.log").read_text(encoding="utf-8"),
            )
            write_json_atomic(
                directory / "recovery.json", recovery.model_dump(mode="json")
            )
            # N03 supplies only the wire identity above. The Developer adapter
            # adds local checkout metadata to the normalized v1 response.
            response = RunnerResponse(
                **network_reply.model_dump(),
                fixture=request.fixture,
                sha=request.sha,
                fixture_sha256=request.fixture_sha256,
                reset=ResetEvidence(verified=True, evidence="recovery.json"),
            )
            response.check_request(request, fixture.contract)
        else:
            response = fixture.parse_response(
                request,
                returncode=returncode,
                stdout=output,
            )
            _check_evidence(directory, response)
        write_json_atomic(directory / "response.json", response.model_dump(mode="json"))
        return response
    except (
        subprocess.TimeoutExpired,
        OSError,
        ValueError,
        RecursionError,
        YAMLError,
    ) as exc:
        if isinstance(exc, subprocess.TimeoutExpired):
            message = f"runner timed out after {RUN_TIMEOUT_SECONDS}s, reset unverified"
        else:
            message = str(exc)
        try:
            write_json_atomic(
                directory / "error.json",
                {
                    "run_id": request.run_id,
                    "returncode": returncode,
                    "error": message,
                    "code": 2,
                    "message": message,
                    "field": "runner",
                },
            )
        except OSError as storage_error:
            raise RunnerError(f"{message}. Cannot save error: {storage_error}") from exc
        raise RunnerExecutionError(message) from exc
