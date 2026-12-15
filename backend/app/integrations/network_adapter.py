"""Translate a validated Developer manifest into the N03 runner's JSON argument."""

import json

from app.integrations.runner import RunnerError, RunnerFixture
from app.parsers.yaml_loader import BACKEND_DIR, load_documents_with_hashes
from app.schemas.manifest import RunnerManifest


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
