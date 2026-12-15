import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

# Dev D01: JSON và YAML phải nằm trong cùng một kịch bản đã kiểm tra đường dẫn.
from app.parsers.paths import scenario_directory, scenario_file
from app.parsers.yaml_loader import load_documents
from app.schemas.contract import Contract
from app.schemas.result import ValidationResult

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _no_duplicate_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}

    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key found: {key}")
        obj[key] = value

    return obj


def _reject_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def parse_json_object(text: str, source: str) -> dict[str, Any]:
    """Decode a single object without silently overwriting duplicate keys."""
    try:
        data = json.loads(
            text,
            object_pairs_hook=_no_duplicate_pairs_hook,
            parse_constant=_reject_constant,
        )
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in {source} at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(data, dict):
        raise TypeError(
            f"Expected top-level JSON object in {source}, got {type(data).__name__}"
        )

    return data


def _read_json(file_path: Path) -> dict[str, Any]:
    if not file_path.exists():
        raise FileNotFoundError(f"JSON file not found: {file_path}")

    if file_path.is_dir():
        raise IsADirectoryError(f"Expected a file, got directory: {file_path}")

    return parse_json_object(file_path.read_text(encoding="utf-8"), str(file_path))


# Dev D01: giữ hàm kiểm tra results độc lập cho các lời gọi cũ của Dev.
def validate_unique_result_ids(data: Mapping[str, Any]) -> None:
    """Ensure every result has a unique non-empty test ID."""
    results = data.get("results")
    if not isinstance(results, list):
        raise TypeError("Expected 'results' to be a list")

    seen_ids: set[str] = set()
    for index, item in enumerate(results):
        if not isinstance(item, Mapping):
            raise TypeError(
                f"Expected object at results[{index}], got {type(item).__name__}"
            )

        test_id = item.get("id")
        if not isinstance(test_id, str) or not test_id.strip():
            raise ValueError(f"Missing or invalid 'id' at results[{index}]")

        if test_id in seen_ids:
            raise ValueError(f"Duplicate result id {test_id!r} at results[{index}]")

        seen_ids.add(test_id)


def validation_result_reader(
    scenario: str,
    filename: str = "validation-result.json",
) -> dict[str, Any]:
    # Dev D01: kiểm tra ID trùng ngay cả khi thư mục mẫu sai chỉ có JSON.
    directory = scenario_directory(BACKEND_DIR, scenario)
    data = _read_json(scenario_file(directory, filename))
    result = ValidationResult.model_validate(data)
    validate_unique_result_ids(data)
    # Dev D02: đối chiếu bản sửa, danh sách test và chính sách trước khi trả dict gốc.
    result.check_contract(Contract.model_validate(load_documents(directory)))
    return data


if __name__ == "__main__":
    print(validation_result_reader("S1"))
