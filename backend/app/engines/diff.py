# Dev D02: dùng chung trình đọc và schema cho lệnh backend và python -m.
import json

from app.parsers.yaml_loader import yaml_loader
from app.schemas.contract import Contract, Snapshot


def _same_value(section: str, old, new) -> bool:
    # Dev D02: chỉ bỏ qua thứ tự đích của route. Tuple TCP vẫn phân biệt chiều.
    if section == "routes":
        return {**old, "dst": set(old["dst"])} == {**new, "dst": set(new["dst"])}
    return old == new


def keyed_diff(
    baseline: Snapshot,
    candidate: Snapshot,
) -> list[dict]:
    """Compare network snapshots by stable resource IDs.

    Return add, remove and update operations while preserving
    previous and current values. Ignore revision labels and
    mapping order.
    """

    before = baseline.model_dump(mode="json")
    after = candidate.model_dump(mode="json")
    changes = []

    for section in ("routes", "attachments", "allow"):
        old = before[section]
        new = after[section]

        for key in sorted(old.keys() | new.keys()):
            if key not in old:
                op = "add"

            elif key not in new:
                op = "remove"

            # Dev D02: so sánh bản chuẩn hóa, giữ nguyên before/after khi xuất JSON.
            elif not _same_value(section, old[key], new[key]):
                op = "update"

            else:
                continue

            changes.append(
                {
                    "id": key,
                    "op": op,
                    "before": old.get(key),
                    "after": new.get(key),
                }
            )

    return changes


def main() -> None:
    # Dev D02: demo S1 chỉ in diff, không thay đổi JSON PENDING hay quyết định gate.
    contract = Contract.model_validate(yaml_loader("S1"))
    changes = keyed_diff(contract.baseline, contract.candidate)
    print(json.dumps(changes, indent=2))


if __name__ == "__main__":
    main()
