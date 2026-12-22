"""Local command line interface; does not contact SUSS."""
import argparse
import json
import os
import sqlite3
from pathlib import Path

from .records import Records


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    importer = actions.add_parser("import-results")
    importer.add_argument("snapshot", type=Path)
    actions.add_parser("results")
    lookup = actions.add_parser("module")
    lookup.add_argument("code")
    args = parser.parse_args()
    store = Records(args.db)
    try:
        if args.action == "import-results":
            added = store.import_snapshot(json.loads(args.snapshot.read_text(encoding="utf-8")))
            print("Imported snapshot" if added else "Snapshot already present")
            return
        data = store.latest()
        if args.action == "module":
            code = args.code.strip().upper()
            data = None if data is None else dict(source=data["source"], as_of=data["as_of"], matches=[
                dict(term=t["start"], **m) for t in data["terms"] for m in t["modules"] if m["code"] == code])
        print(json.dumps(data, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        parser.exit(2, f"AcadNode: {exc}\n")


if __name__ == "__main__":
    main()
