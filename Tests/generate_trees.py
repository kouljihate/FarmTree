#!/usr/bin/env python3
"""Generate sample trees in the local TinyDB store.

Everything stays on this device; there is no network access.
Run from the project root:
    python Tests/generate_trees.py --count 50
"""

import argparse
import os
import random
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from app.config import TREE_KINDS, TREE_STATUSES, TREE_VARIETIES  # noqa: E402
from app import database  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate sample trees in the local database.")
    parser.add_argument("--count", type=int, default=50, help="number of sample trees (default: 50)")
    parser.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    args = parser.parse_args()

    if args.count <= 0:
        print("Count must be positive.")
        return
    if not args.yes:
        reply = input(f"Add up to {args.count} sample trees to {database.DB_PATH}? [y/N] ")
        if reply.strip().lower() not in ("y", "yes"):
            print("Cancelled.")
            return

    database.init_db()
    statuses = [label for label, _ in TREE_STATUSES]
    created = 0
    for i in range(args.count):
        tree_number = i + 1
        sector = i // 100 + 1
        zone = i // 20 % 5 + 1
        row = i // 4 % 5 + 1
        tree_code = f"S{sector}Z{zone}R{row}T{tree_number}"
        kind = random.choice(TREE_KINDS)
        variety = random.choice(TREE_VARIETIES.get(kind, ["Other"]))
        try:
            database.insert_tree(tree_code, kind, variety, "", "", random.choice(statuses), "sample data")
            created += 1
        except ValueError:
            pass

    print(f"Added {created} sample trees. Total trees: {database.count_trees()}")
    print(f"Local database: {database.DB_PATH}")
    database.get_db().close()


if __name__ == "__main__":
    main()
