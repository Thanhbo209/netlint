from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError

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
                    key_node.start_mark
                ) from exc

            if key in mapping:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found duplicate key {key!r} at line {key_node.start_mark.line + 1}",
                    key_node.start_mark
                )

            mapping[key] = self.construct_object(value_node, deep=deep)

        return mapping


def _parse_yaml_file(yaml_file: Path) -> dict[str, Any]:
    with open(yaml_file, "r", encoding="utf-8") as stream:
        data = yaml.load(stream, Loader=UniqueKeySafeLoader)

    if data is None:
        raise ValueError(f"YAML file is empty: {yaml_file}")

    if not isinstance(data, dict):
        raise TypeError(
            f"Expected top-level mapping in {yaml_file}, got {type(data).__name__}"
        )

    return data

def yaml_loader(scenario: str) -> dict[str, Any]:
    base_path = (BACKEND_DIR/ "contracts" / "v1" / "examples").resolve()
    yaml_path = (base_path / scenario).resolve()

    if not yaml_path.is_relative_to(base_path) or yaml_path == base_path:
        raise ValueError(f"Invalid scenario path: {scenario}")
    
    if not yaml_path.exists():
        raise FileNotFoundError(f"Scenario directory not found: {yaml_path}")
    
    if not yaml_path.is_dir():
        raise NotADirectoryError(f"Expect a directory, got file: {yaml_path}")

    present_files = {p.name for p in yaml_path.glob("*.yaml")}
    missing_files = sorted(REQUIRED_FILES - present_files)

    if missing_files:
        raise ValueError(f"Missing required contract files: {'. '.join(missing_files)}")
        
    yaml_files = sorted(yaml_path.glob("*.yaml"))

    if not yaml_files:
        raise ValueError(f"No YAML files found in: {yaml_path}")

    return {
        yaml_file.stem: _parse_yaml_file(yaml_file)
        for yaml_file in yaml_files
    }

if __name__ == "__main__":
    print(yaml_loader("S1"))
