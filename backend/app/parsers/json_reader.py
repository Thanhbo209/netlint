import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[2]

REQUIRED_TOP_LEVEL_KEYS = {
    "version",
    "results",
    "gate"
}

def _no_duplicate_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}

    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key found: {key}")
        obj[key] = value

    return obj

def _resolve_dir(base_dir: Path, scenario: str, filename: str) -> Path:
    resolved_base = base_dir.resolve()
    scenario_dir = (resolved_base / scenario).resolve()

    if not scenario_dir.is_relative_to(resolved_base) or scenario_dir == resolved_base:
        raise ValueError(f"Invalid scenario directory: {scenario!r}")

    target_file = (scenario_dir / filename).resolve()
    if not target_file.is_relative_to(scenario_dir) or target_file == scenario_dir:
        raise ValueError(
            f"Filename escapes or points to scenario directory: {filename!r}"
        )

    return target_file


def _read_json(file_path: Path) -> dict[str, Any]:
    if not file_path.exists():
        raise FileNotFoundError(f"JSON file not found: {file_path}")

    if file_path.is_dir():
        raise IsADirectoryError(f"Expected a file, got directory: {file_path}")

    try:
        with open(file_path, "r", encoding="utf-8") as stream:
            data = json.load(stream, object_pairs_hook=_no_duplicate_pairs_hook)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in {file_path} at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(data, dict):
        raise TypeError(
            f"Expected top-level JSON object in {file_path}, got {type(data).__name__}"
        )

    missing_keys = sorted(REQUIRED_TOP_LEVEL_KEYS - data.keys())
    if missing_keys:
        raise ValueError(
            f"Missing required keys in {file_path}: {', '.join(missing_keys)}"
        )

    return data

def validate_unique_result_ids(data: Mapping[str, Any]) -> None:
    """Ensure every item in `results` has a unique non-empty `id`."""
    results = data.get("results")
    if not isinstance(results, list):
        raise TypeError("Expected 'results' to be a list")

    seen_ids: set[str] = set()
    for index, item in enumerate(results):
        if not isinstance(item, Mapping):
            raise TypeError(f"Expected object at results[{index}], got {type(item).__name__}")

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
    base_path = BACKEND_DIR / "contracts" / "v1" / "examples"
    json_path = _resolve_dir(base_path, scenario, filename)
    data = _read_json(json_path)
    validate_unique_result_ids(data)
    return data


if __name__ == "__main__":
    print(validation_result_reader("S1"))
