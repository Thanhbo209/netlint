"""Wire format shared by the Netlint CLI and the lab runner."""

from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, field_validator, model_validator

from app.parsers.yaml_loader import REQUIRED_FILES
from app.schemas.contract import Contract, ContractModel, Document, Id, IdList
from app.schemas.result import ProbeResult, RunId

RunMode = Literal["full", "selective", "diagnostic"]
GitSha = Annotated[str, Field(pattern=r"^([0-9a-f]{40}|[0-9a-f]{64})$")]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class RunIdentity(Document):
    run_id: RunId
    fixture: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
    revision: Id
    sha: GitSha
    fixture_sha256: dict[str, Sha256]

    @field_validator("fixture_sha256")
    @classmethod
    def check_files(cls, hashes: dict[str, str]) -> dict[str, str]:
        if hashes.keys() != REQUIRED_FILES:
            raise ValueError(
                f"unexpected or missing files: {sorted(hashes.keys() ^ REQUIRED_FILES)}"
            )
        return hashes


class RunnerManifest(RunIdentity):
    mode: RunMode
    selected: IdList = Field(min_length=1)
    timeout_ms: Annotated[int, Field(strict=True, gt=0, le=1500)]

    def check_contract(self, contract: Contract) -> None:
        if self.revision != contract.candidate.revision:
            raise ValueError("revision does not match candidate")
        if self.timeout_ms != contract.test_cases.timeout_ms:
            raise ValueError("timeout_ms does not match test-cases.yaml")

        tests = contract.test_cases.tests
        selected = set(self.selected)
        if unknown := selected - tests.keys():
            raise ValueError(f"unknown selected IDs: {sorted(unknown)}")
        if self.mode == "diagnostic":
            if self.fixture != "S1" or self.selected != ["T3"]:
                raise ValueError("diagnostic mode only supports S1 with T3")
            return

        required = {
            key for key, probe in tests.items() if self.mode == "full" or probe.always
        }
        if missing := required - selected:
            raise ValueError(f"missing required IDs: {sorted(missing)}")


class ResetEvidence(ContractModel):
    verified: StrictBool
    evidence: Annotated[str, Field(pattern=r"\S")]


class RunnerResponse(RunIdentity):
    """Only selected probes are returned. The CLI owns SKIPPED rows and the gate."""

    results: list[ProbeResult] = Field(min_length=1)
    reset: ResetEvidence

    @model_validator(mode="after")
    def check_completed(self) -> Self:
        if not self.reset.verified:
            raise ValueError("baseline reset was not verified")
        seen = set()
        for row in self.results:
            if row.id in seen:
                raise ValueError(f"duplicate result ID: {row.id}")
            seen.add(row.id)
            if row.status not in {"PASS", "FAIL"}:
                raise ValueError(f"{row.id}: expected a completed measurement")
            if isinstance(row.evidence, str) and not row.evidence.strip():
                raise ValueError(f"{row.id}: blank evidence")
        return self

    def check_request(self, request: RunnerManifest, contract: Contract) -> None:
        request.check_contract(contract)
        for field in RunIdentity.model_fields:
            if getattr(self, field) != getattr(request, field):
                raise ValueError(f"runner {field} does not match request")

        returned = {row.id for row in self.results}
        if mismatch := returned ^ set(request.selected):
            raise ValueError(f"runner IDs differ from selected: {sorted(mismatch)}")
        for row in self.results:
            probe = contract.test_cases.tests[row.id]
            if row.expected != contract.policies.flows[probe.policy].expect:
                raise ValueError(
                    f"{row.id}: expected does not match policy {probe.policy}"
                )
