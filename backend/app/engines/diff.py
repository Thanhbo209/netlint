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
    print(before)
    print(after)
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

    data = yaml_loader("S1")

    baseline = Snapshot.model_validate(data["baseline"])
    candidate = Snapshot.model_validate(data["candidate"])

    changes = keyed_diff(baseline, candidate)

    print(json.dumps(changes, indent=2))