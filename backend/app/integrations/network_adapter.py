"""Translate Developer requests and check the N03 runner's response envelope."""

import json

from app.integrations.runner import RunnerError, RunnerFixture
from app.parsers.json_reader import parse_json_object
from app.parsers.yaml_loader import BACKEND_DIR, load_documents_with_hashes
from app.schemas.contract import Document, Id
from app.schemas.manifest import RunnerManifest
from app.schemas.result import ProbeResult, RunId


class NetworkResponse(Document):
    """N03 reports measurements on stdout. Recovery is logged separately."""

    run_id: RunId
    revision: Id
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


def parse_network_response(
    fixture: RunnerFixture, request: RunnerManifest, stdout: str
) -> NetworkResponse:
    """Bind the reply to this request without asserting evidence or reset validity."""
    try:
        reply = NetworkResponse.model_validate(parse_json_object(stdout, "N03 stdout"))
    except (TypeError, ValueError) as exc:
        raise RunnerError(f"Invalid N03 response: {exc}") from exc

    for field in ("version", "run_id", "revision"):
        if getattr(reply, field) != getattr(request, field):
            raise RunnerError(f"N03 {field} does not match request")
    if [row.id for row in reply.results] != request.selected:
        raise RunnerError("N03 results must match selected IDs in order")
    contract = fixture.contract
    for row in reply.results:
        policy = contract.test_cases.tests[row.id].policy
        if row.expected != contract.policies.flows[policy].expect:
            raise RunnerError(f"{row.id}: N03 expected does not match {policy}")
        if row.status not in {"PASS", "FAIL"}:
            raise RunnerError(f"{row.id}: incomplete N03 measurement")
    return reply
