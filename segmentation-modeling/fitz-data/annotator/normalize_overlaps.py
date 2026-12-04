"""Make organoid masks disjoint in every saved annotation file (later masks in a file win)."""
import argparse
import json
from pathlib import Path

import geometry

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--annotations", type=Path, default=PROJECT_ROOT / "data" / "annotations")
    parser.add_argument("--dry-run", action="store_true", help="report changes without writing")
    args = parser.parse_args()

    changed = removed = files = 0
    for path in sorted(args.annotations.rglob("*.json")):
        record = json.loads(path.read_text())
        before = record["annotations"]
        after = geometry.resolve_organoid_overlaps(before)
        files += 1
        if after == before:
            continue
        changed += 1
        removed += max(len(before) - len(after), 0)
        if not args.dry_run:
            record["annotations"] = after
            path.write_text(json.dumps(record))
    action = "would change" if args.dry_run else "changed"
    print(f"{files} files checked, {action} {changed} ({removed} fully covered masks dropped)")


if __name__ == "__main__":
    main()
