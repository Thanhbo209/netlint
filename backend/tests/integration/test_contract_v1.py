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
