"""Translate Developer requests and validate N03 measurements against the contract."""

import json
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from app.integrations.runner import RunnerError, RunnerFixture
from app.parsers.json_reader import parse_json_object
from app.parsers.yaml_loader import BACKEND_DIR, load_documents_with_hashes
from app.schemas.contract import Address, Contract, ContractModel, Document, Id, Port
from app.schemas.manifest import RunnerManifest
from app.schemas.result import ProbeResult, RunId

PacketCount = Annotated[int, Field(strict=True, ge=0)]


class NetworkEvidence(ContractModel):
    """Inline evidence emitted by N03 for a single TCP measurement."""

    src: Address
    sport: Port
    dst: Address
    port: Port
    listener: Literal["ready"]
    tcp: Literal["connected", "timeout"]
    fw: Literal["accept", "drop"]
    packets_before: PacketCount
    packets_after: PacketCount


class NetworkResponse(Document):
    """N03 reports measurements on stdout. Recovery is logged separately."""

    run_id: RunId
    revision: Id
    results: list[ProbeResult]


class NetworkRecovery(ContractModel):
    """Developer verification of the final baseline state in this run's stderr."""

    run_id: RunId
    stage: Literal["baseline", "reset"]
    evidence: Literal["stderr.log"] = "stderr.log"
    results: list[ProbeResult]


def build_network_manifest(fixture: RunnerFixture, request: RunnerManifest) -> str:
    """Return one JSON argument without modifying the full local request."""
    # Recheck identity and selection before dropping fields N03 cannot accept.
    request = fixture.parse_manifest(request.model_dump_json())
    if (request.fixture, request.revision) not in {("Baseline", "b1"), ("S1", "c1")}:
        raise RunnerError("N03 supports only Baseline/b1 and S1/c1")

    # N03 always reads its own S1 files. A custom --dir with the same name must
    # describe those same inputs, even though only one digest travels over argv.
    _, hashes = load_documents_with_hashes(BACKEND_DIR / "contracts/v1/examples/S1")
    if request.revision == "b1":
        hashes["candidate.yaml"] = hashes["baseline.yaml"]
    if request.fixture_sha256 != hashes:
        raise RunnerError("fixture_sha256 does not match the N03 S1 catalog")

    payload = {
        "version": request.version,
        "run_id": request.run_id,
        "fixture": "S1",
        "revision": request.revision,
        "selected": request.selected,
        "timeout_ms": request.timeout_ms,
        "sha256": hashes["candidate.yaml"],
    }
    return json.dumps(payload, separators=(",", ":"))


def check_network_measurement(contract: Contract, row: ProbeResult) -> None:
    """Check one probe independently of the stage that produced it."""
    probe = contract.test_cases.tests.get(row.id)
    if probe is None:
        raise RunnerError(f"{row.id}: unknown N03 probe")
    flow = contract.policies.flows[probe.policy]
    if row.expected != flow.expect:
        raise RunnerError(f"{row.id}: N03 expected does not match {probe.policy}")
    if row.status not in {"PASS", "FAIL"} or row.actual not in {"ALLOW", "DENY"}:
        raise RunnerError(f"{row.id}: incomplete or unsupported N03 measurement")

    try:
        evidence = NetworkEvidence.model_validate(row.evidence)
    except ValidationError as exc:
        raise RunnerError(f"{row.id}: invalid N03 evidence: {exc}") from exc

    # The S1 endpoints each have one interface. The source port is ephemeral.
    nodes = contract.topology.nodes
    if list(nodes[flow.src].values()) != [evidence.src]:
        raise RunnerError(f"{row.id}: evidence src does not match {flow.src}")
    if list(nodes[flow.dst].values()) != [evidence.dst]:
        raise RunnerError(f"{row.id}: evidence dst does not match {flow.dst}")
    if evidence.port != flow.port:
        raise RunnerError(f"{row.id}: evidence port does not match {probe.policy}")

    # Compare with actual behavior so a confirmed policy violation remains FAIL.
    required = ("connected", "accept") if row.actual == "ALLOW" else ("timeout", "drop")
    if (evidence.tcp, evidence.fw) != required:
        raise RunnerError(
            f"{row.id}: TCP and firewall evidence contradict {row.actual}"
        )
    if evidence.packets_after <= evidence.packets_before:
        raise RunnerError(f"{row.id}: firewall packet counter did not increase")


def parse_network_response(
    fixture: RunnerFixture, request: RunnerManifest, stdout: str
) -> NetworkResponse:
    """Bind the reply to this request and verify each probe's inline evidence."""
    try:
        reply = NetworkResponse.model_validate(parse_json_object(stdout, "N03 stdout"))
    except (TypeError, ValueError) as exc:
        raise RunnerError(f"Invalid N03 response: {exc}") from exc

    for field in ("version", "run_id", "revision"):
        if getattr(reply, field) != getattr(request, field):
            raise RunnerError(f"N03 {field} does not match request")
    if [row.id for row in reply.results] != request.selected:
        raise RunnerError("N03 results must match selected IDs in order")
    for row in reply.results:
        check_network_measurement(fixture.contract, row)
    return reply


def verify_network_recovery(
    contract: Contract, reply: NetworkResponse, stderr: str
) -> NetworkRecovery:
    """Verify N03's ordered stage logs against the already checked stdout reply."""
    if reply.revision not in {"b1", "c1"}:
        raise RunnerError(f"Unsupported N03 revision: {reply.revision}")
    measured = "candidate" if reply.revision == "c1" else "baseline"
    final = "reset" if reply.revision == "c1" else "baseline"
    stdout_rows = {row.id: row for row in reply.results}
    tests = contract.test_cases.tests
    expected = [("baseline", tid) for tid in tests]
    if reply.revision == "c1":
        expected.extend(("candidate", tid) for tid in stdout_rows)
        expected.extend(("reset", tid) for tid in tests)
    pending = iter(expected)

    # Route checks and other human-readable diagnostics share this stream.
    recovered = []
    for line in stderr.splitlines():
        parts = line.split(maxsplit=1)
        if not parts or parts[0] not in {"baseline", "candidate", "reset"}:
            continue
        stage = parts[0]
        if len(parts) != 2:
            raise RunnerError(f"N03 {stage}: missing measurement")
        try:
            row = ProbeResult.model_validate(parse_json_object(parts[1], stage))
            check_network_measurement(contract, row)
        except (TypeError, ValueError) as exc:
            raise RunnerError(f"N03 {stage}: {exc}") from exc
        target = next(pending, None)
        if target is None:
            raise RunnerError(f"N03 unexpected extra {stage} {row.id}")
        if target != (stage, row.id):
            raise RunnerError(
                f"N03 expected {target[0]} {target[1]}, got {stage} {row.id}"
            )
        if stage != "candidate" and row.status != "PASS":
            raise RunnerError(f"N03 {stage}: {row.id} failed baseline policy")
        if stage == measured and row.id in stdout_rows and stdout_rows[row.id] != row:
            raise RunnerError(f"N03 {measured}: {row.id} differs from stdout")
        if stage == final:
            recovered.append(row)

    if missing := next(pending, None):
        raise RunnerError(f"N03 missing {missing[0]} {missing[1]}")
    return NetworkRecovery(run_id=reply.run_id, stage=final, results=recovered)
