from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError

# Dev D01: dùng chung cách xác định thư mục và tệp với trình đọc JSON.
from app.parsers.paths import scenario_directory, scenario_file

BACKEND_DIR = Path(__file__).resolve().parents[2]

REQUIRED_FILES = {
    "baseline.yaml",
    "candidate.yaml",
    "policies.yaml",
    "test-cases.yaml",
    "topology.yaml",
}


class UniqueKeySafeLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate keys in YAML mappings."""

    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[Any, Any]:
        if not isinstance(node, yaml.MappingNode):
            raise ConstructorError(
                None,
                None,
                f"Expected a mapping node, got {node.id}",
                node.start_mark,
            )

        mapping: dict[Any, Any] = {}

        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)

            try:
                hash(key)
            except TypeError as exc:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found unhashable key {key!r}",
                    key_node.start_mark,
                ) from exc

            if key in mapping:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found duplicate key {key!r} at line {key_node.start_mark.line + 1}",
                    key_node.start_mark,
                )

            mapping[key] = self.construct_object(value_node, deep=deep)

        return mapping


def _parse_yaml(text: str, yaml_file: Path) -> dict[str, Any]:
    data = yaml.load(text, Loader=UniqueKeySafeLoader)

    if data is None:
        raise ValueError(f"YAML file is empty: {yaml_file}")

    if not isinstance(data, dict):
        raise TypeError(
            f"Expected top-level mapping in {yaml_file}, got {type(data).__name__}"
        )

    return data


def yaml_loader(scenario: str) -> dict[str, Any]:
    # Dev D01: giữ API cũ, tách phần đọc để JSON đối chiếu đúng thư mục.
    return load_documents(scenario_directory(BACKEND_DIR, scenario))


def load_documents(directory: Path) -> dict[str, Any]:
    documents, _ = load_documents_with_hashes(directory)
    return documents


def load_documents_with_hashes(
    directory: Path,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Hash the same UTF-8 text we parse, with LF endings on Windows and Linux."""
    # Dev D01: v1 có đúng 5 YAML. Báo cả tệp thiếu và tên dư do gõ nhầm.
    present_files = {
        p.name for p in directory.iterdir() if p.suffix.lower() in {".yaml", ".yml"}
    }
    missing_files = sorted(REQUIRED_FILES - present_files)
    if missing_files:
        raise ValueError(f"Missing required contract files: {', '.join(missing_files)}")
    extra = sorted(present_files - REQUIRED_FILES)
    if extra:
        raise ValueError(f"Unexpected contract files: {', '.join(extra)}")

    documents = {}
    hashes = {}
    for name in sorted(REQUIRED_FILES):
        path = scenario_file(directory, name)
        text = path.read_text(encoding="utf-8")
        documents[Path(name).stem] = _parse_yaml(text, path)
        hashes[name] = sha256(text.encode("utf-8")).hexdigest()
    return documents, hashes


if __name__ == "__main__":
    print(yaml_loader("S1"))
