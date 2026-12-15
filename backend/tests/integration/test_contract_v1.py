# Dev D01: chỉ sửa JSON trong bản sao tạm để giữ nguyên mẫu của hai nhóm.
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from yaml.constructor import ConstructorError

from app.parsers import json_reader, yaml_loader


def test_s1_pending_result_matches_yaml_contract():
    inputs = yaml_loader.yaml_loader("S1")
    result = json_reader.validation_result_reader("S1")

    assert set(inputs) == {
        "topology",
        "baseline",
        "candidate",
        "policies",
        "test-cases",
    }
    assert all(doc["version"] == "1.0" for doc in inputs.values())
    assert result["version"] == "1.0"
    assert result["base"] == inputs["baseline"]["revision"]
    assert result["revision"] == inputs["candidate"]["revision"]
    assert result["gate"] == "PENDING"
    assert result["exit_code"] is None
    assert result["diff"] is None
    assert result["impact"] is None
    assert result["static_checks"] == []

    tests = inputs["test-cases"]["tests"]
    flows = inputs["policies"]["flows"]
    assert sorted(tests) == ["T1", "T2", "T3", "T4", "T5", "T6"]
    assert sorted(result["selected"]) == sorted(tests)
    assert sorted(row["id"] for row in result["results"]) == sorted(tests)
    for row in result["results"]:
        policy = tests[row["id"]]["policy"]
        assert row["expected"] == flows[policy]["expect"]
        assert row["status"] == "PENDING"
        assert row["actual"] is None
        assert row["ms"] is None
        assert row["evidence"] is None


def test_reader_rejects_duplicate_result_ids():
    with pytest.raises(ValueError, match="Duplicate result id 'T1'"):
        json_reader.validation_result_reader("invalid", "duplicate-result-id.json")


@pytest.fixture
def scenario_copy(monkeypatch):
    # Avoid sharing pytest's per-user temp directory across Windows sessions.
    relative = "contracts/v1/examples/S1"
    with TemporaryDirectory(prefix="netlint-") as directory:
        root = Path(directory)
        scenario = shutil.copytree(yaml_loader.BACKEND_DIR / relative, root / relative)
        monkeypatch.setattr(yaml_loader, "BACKEND_DIR", root)
        monkeypatch.setattr(json_reader, "BACKEND_DIR", root)
        yield scenario


def test_loader_rejects_duplicate_yaml_rule_ids(scenario_copy):
    baseline = scenario_copy / "baseline.yaml"
    text = baseline.read_text(encoding="utf-8")
    rule = next(line for line in text.splitlines() if line.lstrip().startswith("F1:"))
    baseline.write_text(text.replace(rule, f"{rule}\n{rule}", 1), encoding="utf-8")

    with pytest.raises(ConstructorError, match="duplicate key 'F1'"):
        yaml_loader.yaml_loader("S1")


def test_reader_rejects_duplicate_json_keys(scenario_copy):
    (scenario_copy / "validation-result.json").write_text(
        '{"version":"1.0","results":[],"gate":"PENDING","gate":"PASS"}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate JSON key found: gate"):
        json_reader.validation_result_reader("S1")


# Dev D01: tái hiện lỗi selected của Review-D01 và từng lỗi đối chiếu v1.
@pytest.mark.parametrize(
    "change, message",
    [
        (lambda d: d["selected"].append("T1"), "T1"),
        (lambda d: d.pop("selected"), "selected"),
        (lambda d: d.pop("results"), "results"),
        (lambda d: d.pop("run_id"), "run_id"),
        (lambda d: d.update(run_id="  "), "run_id"),
        (lambda d: d.update(version="2.0"), "version"),
        (lambda d: d.update(version=1.0), "version"),
        (lambda d: d.update(extra=True), "extra"),
        (lambda d: d.update(base="b9"), "base"),
        (lambda d: d.update(revision="c9"), "revision"),
        (lambda d: d["results"].pop(2), "T3"),
        (lambda d: d["selected"].remove("T3"), "T3"),
        (lambda d: d["results"][2].update(id="T99"), "T99"),
        (lambda d: d["selected"].append("T99"), "T99"),
        (lambda d: d["results"][2].update(expected="DENY"), "T3"),
        (lambda d: d["results"][2].update(actual="ALLOW"), "T3"),
        (lambda d: d["results"][2].update(ms=0), "T3"),
        (lambda d: d["results"][2].update(status="SKIPPED"), "T3"),
        (lambda d: d["results"][2].update(evidence="log.txt"), "T3"),
        (lambda d: d["results"][2].update(status="PASS"), "T3"),
        (lambda d: d.update(gate="PASS", exit_code=0), "PENDING"),
        (lambda d: d.update(exit_code=0), "exit_code"),
    ],
)
def test_reader_rejects_invalid_s1_result(scenario_copy, change, message):
    path = scenario_copy / "validation-result.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        json_reader.validation_result_reader("S1")


def test_selective_result_keeps_unselected_tests(scenario_copy):
    # Dev D01: test bỏ qua giữ một dòng SKIPPED, thứ tự kết quả không quan trọng.
    path = scenario_copy / "validation-result.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["mode"] = "selective"
    data["selected"].remove("T3")
    data["results"][2]["status"] = "SKIPPED"
    data["results"].reverse()
    path.write_text(json.dumps(data), encoding="utf-8")
    assert json_reader.validation_result_reader("S1") == data


def test_loader_requires_all_five_files(scenario_copy):
    # Dev D01: thiếu một YAML phải báo đúng tên tệp.
    (scenario_copy / "policies.yaml").unlink()
    with pytest.raises(ValueError, match="policies.yaml"):
        yaml_loader.yaml_loader("S1")


def test_loader_rejects_unexpected_yaml(scenario_copy):
    # Dev D01: tên YAML sai phải bị phát hiện trước khi đọc nội dung.
    (scenario_copy / "policy.yaml").write_text("typo: true", encoding="utf-8")
    with pytest.raises(ValueError, match="policy.yaml"):
        yaml_loader.yaml_loader("S1")


def test_reader_compares_both_lists_to_catalog(scenario_copy):
    # Dev D02: hai danh sách khớp nhau vẫn có thể cùng bỏ mất T3.
    path = scenario_copy / "validation-result.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["results"].pop(2)
    data["selected"].remove("T3")
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="T3"):
        json_reader.validation_result_reader("S1")


def test_reader_keeps_mandatory_tests_in_selective_mode(scenario_copy):
    # Dev D02: luôn chọn T4 vì test-cases.yaml đặt always=true.
    path = scenario_copy / "validation-result.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["mode"] = "selective"
    data["selected"].remove("T4")
    data["results"][3]["status"] = "SKIPPED"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="T4"):
        json_reader.validation_result_reader("S1")


def test_readers_keep_files_inside_fixture():
    # Dev D01: hai trình đọc cùng kiểm tra thư mục gốc và giới hạn tên tệp.
    with pytest.raises(ValueError, match="scenario"):
        yaml_loader.yaml_loader("..")
    with pytest.raises(ValueError, match="scenario"):
        json_reader.validation_result_reader(".")
    with pytest.raises(ValueError, match="Filename"):
        json_reader.validation_result_reader(
            "S1", "../invalid/duplicate-result-id.json"
        )
