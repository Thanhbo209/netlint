"""Prepare a request and verify the runner's wire messages without running the lab."""

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from app.parsers.json_reader import parse_json_object
from app.parsers.yaml_loader import load_documents_with_hashes
from app.schemas.contract import Contract
from app.schemas.manifest import RunMode, RunnerManifest, RunnerResponse


class RunnerError(ValueError):
    """The CLI must treat this run as ERROR, never as a measured probe failure."""


@dataclass(frozen=True)
class RunnerFixture:
    """Local inputs resolved independently on each side of the runner interface."""

    name: str
    sha: str
    hashes: dict[str, str]
    contract: Contract

    @classmethod
    def load(cls, directory: Path, *, sha: str) -> "RunnerFixture":
        """Use a trusted catalog directory, never a path taken from runner JSON."""
        directory = directory.resolve()
        documents, hashes = load_documents_with_hashes(directory)
        return cls(directory.name, sha, hashes, Contract.model_validate(documents))

    def build_manifest(
        self,
        *,
        mode: RunMode = "full",
        selected: list[str] | None = None,
        run_id: str | None = None,
    ) -> RunnerManifest:
        tests = self.contract.test_cases
        request = RunnerManifest(
            version=self.contract.topology.version,
            run_id=uuid4().hex if run_id is None else run_id,
            fixture=self.name,
            revision=self.contract.candidate.revision,
            sha=self.sha,
            fixture_sha256=self.hashes,
            mode=mode,
            selected=list(tests.tests) if selected is None else selected,
            timeout_ms=tests.timeout_ms,
        )
        request.check_contract(self.contract)
        return request

    def _check_identity(self, request: RunnerManifest) -> None:
        if request.fixture != self.name:
            raise RunnerError("fixture does not match the local catalog entry")
        if request.sha != self.sha:
            raise RunnerError("sha does not match the local checkout")
        if request.fixture_sha256 != self.hashes:
            raise RunnerError("fixture_sha256 does not match the local YAML files")

    def parse_manifest(self, text: str) -> RunnerManifest:
        """Runner side: check the request against the local inputs before applying it."""
        try:
            request = RunnerManifest.model_validate(parse_json_object(text, "request"))
            self._check_identity(request)
            request.check_contract(self.contract)
        except (TypeError, ValueError) as exc:
            raise RunnerError(f"Invalid runner request: {exc}") from exc
        return request

    def parse_response(
        self, request: RunnerManifest, *, returncode: int, stdout: str
    ) -> RunnerResponse:
        """CLI side: exit 0 means measurement completed, even if a probe failed."""
        if returncode != 0:
            raise RunnerError(f"runner exited with code {returncode}")
        self._check_identity(request)
        try:
            response = RunnerResponse.model_validate(
                parse_json_object(stdout, "stdout")
            )
            response.check_request(request, self.contract)
        except (TypeError, ValueError) as exc:
            raise RunnerError(f"Invalid runner response: {exc}") from exc
        return response


if __name__ == "__main__":
    import subprocess

    from app.parsers.paths import scenario_directory
    from app.parsers.yaml_loader import BACKEND_DIR

    sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=BACKEND_DIR, text=True
    ).strip()
    fixture = RunnerFixture.load(scenario_directory(BACKEND_DIR, "S1"), sha=sha)
    request = fixture.build_manifest(mode="diagnostic", selected=["T3"])
    print(request.model_dump_json(indent=2))
