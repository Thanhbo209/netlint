from app.schemas.contract import Snapshot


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

            elif old[key] != new[key]:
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


if __name__ == "__main__":
    import json

    from app.parsers.yaml_loader import yaml_loader
    from app.schemas.contract import Contract

    contract = Contract.model_validate(yaml_loader("S1"))
    changes = keyed_diff(contract.baseline, contract.candidate)

    print(json.dumps(changes, indent=2))
