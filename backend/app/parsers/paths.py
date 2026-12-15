from pathlib import Path


def scenario_directory(backend: Path, scenario: str) -> Path:
    # Dev D01: cả hai trình đọc chỉ nhận thư mục nằm trong examples.
    base = (backend / "contracts" / "v1" / "examples").resolve()
    directory = (base / scenario).resolve()
    if directory == base or not directory.is_relative_to(base):
        raise ValueError(f"Invalid scenario directory: {scenario!r}")
    if not directory.exists():
        raise FileNotFoundError(f"Scenario directory not found: {directory}")
    if not directory.is_dir():
        raise NotADirectoryError(f"Expected a directory, got file: {directory}")
    return directory


def scenario_file(directory: Path, name: str) -> Path:
    # Dev D01: kiểm tra đích thật của từng tệp, kể cả khi tệp là liên kết.
    target = (directory / name).resolve()
    if target == directory or not target.is_relative_to(directory):
        raise ValueError(f"Filename escapes or points to scenario directory: {name!r}")
    return target
