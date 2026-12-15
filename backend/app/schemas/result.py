# Dev D01: thay kiểm tra ba khóa JSON rời rạc bằng schema v1 cho kết quả và từng test.
"""Validate the v1 result file against its own five YAML inputs."""

from typing import Annotated, Literal, Self

from pydantic import Field, StrictInt, model_validator

from app.schemas.contract import Contract, ContractModel, Document, Id, IdList

RunId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class ProbeResult(ContractModel):
    id: Id
    expected: Literal["ALLOW", "DENY"]
    actual: Literal["ALLOW", "DENY", "UNREACHABLE"] | None
    status: Literal["PENDING", "SKIPPED", "PASS", "FAIL", "ERROR"]
    ms: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)] | None
    evidence: str | dict | None

    @model_validator(mode="after")
    def check_measurement(self) -> Self:
        # Dev D01: test chưa chạy hoặc bị bỏ qua không có số đo TCP.
        if self.status in {"PENDING", "SKIPPED"}:
            if self.actual is not None or self.ms is not None:
                raise ValueError(
                    f"{self.id}: {self.status} requires null actual and ms"
                )
            if self.status == "PENDING" and self.evidence is not None:
                raise ValueError(f"{self.id}: PENDING cannot have evidence")
        elif self.status in {"PASS", "FAIL"}:
            if self.actual is None or self.ms is None or not self.evidence:
                raise ValueError(f"{self.id}: missing measurement or evidence")
            if (self.actual == self.expected) != (self.status == "PASS"):
                raise ValueError(f"{self.id}: status contradicts actual and expected")
        return self


class ValidationResult(Document):
    # Dev D01: run_id theo định dạng v1, selected kế thừa kiểm tra trùng từ IdList.
    run_id: RunId
    revision: Id
    base: Id
    mode: Literal["full", "selective"]
    reason: str
    selected: IdList
    diff: list[dict] | None
    impact: list[dict] | None
    static_checks: list[dict]
    results: list[ProbeResult]
    gate: Literal["PENDING", "PASS", "FAIL", "ERROR"]
    exit_code: StrictInt | None

    @model_validator(mode="after")
    def check_consistency(self) -> Self:
        # Dev D01: đối chiếu mã thoát đã ghi, không tự quyết định gate của CLI.
        codes = {"PENDING": None, "PASS": 0, "FAIL": 1, "ERROR": 2}
        if self.exit_code != codes[self.gate]:
            raise ValueError(f"exit_code does not match gate {self.gate}")
        statuses = {row.status for row in self.results}
        if self.gate in {"PASS", "FAIL"} and "PENDING" in statuses:
            raise ValueError(f"{self.gate} with PENDING probes")
        if self.gate == "PENDING" and statuses - {"PENDING", "SKIPPED"}:
            raise ValueError("PENDING fixture contains completed probes")
        if self.gate == "PASS" and (
            statuses - {"PASS", "SKIPPED"}
            or self.diff is None
            or self.impact is None
            or any(check.get("status") != "PASS" for check in self.static_checks)
        ):
            raise ValueError("PASS requires successful probes, checks, diff and impact")
        return self

    def check_contract(self, contract: Contract) -> None:
        # Dev D02: không ghép kết quả của cặp revision khác vào kịch bản đang đọc.
        if self.base != contract.baseline.revision:
            raise ValueError("base does not match baseline.revision")
        if self.revision != contract.candidate.revision:
            raise ValueError("revision does not match candidate.revision")

        # Dev D02: dùng YAML làm chuẩn để phát hiện cả khi hai danh sách cùng thiếu ID.
        tests = contract.test_cases.tests
        returned = {row.id for row in self.results}
        if returned != tests.keys():
            raise ValueError(
                f"results IDs differ from test-cases: {sorted(returned ^ tests.keys())}"
            )
        selected = set(self.selected)
        if unknown := selected - tests.keys():
            raise ValueError(f"unknown selected IDs: {sorted(unknown)}")
        for row in self.results:
            probe = tests[row.id]
            flow = contract.policies.flows[probe.policy]
            if row.expected != flow.expect:
                raise ValueError(
                    f"{row.id}: expected does not match policy {probe.policy}"
                )
            if row.id not in selected and (self.mode == "full" or probe.always):
                raise ValueError(f"{row.id}: required test missing from selected")
            should_skip = row.id not in selected
            if should_skip != (row.status == "SKIPPED"):
                raise ValueError(f"{row.id}: selected and SKIPPED disagree")
