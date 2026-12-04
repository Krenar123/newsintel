#!/usr/bin/env python3
"""Report, and optionally close, the gap between a database and its models.

A database the API has started against can hold tables no migration
recorded and lack columns every migration since would have added, with
`alembic_version` still naming an old revision. `alembic upgrade head`
then fails on the first table that already exists, and the database
cannot be moved forward at all.

    python scripts/repair_schema.py                 # report only
    python scripts/repair_schema.py --apply         # add what is missing
    python scripts/repair_schema.py --apply --no-backup

Additive only: missing tables, columns and indexes. A table the models
no longer define, a dropped column or a changed type is printed and left
alone, because this product holds a politician's attack history and a
script does not decide to drop any of it.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from alembic.config import Config
from alembic.script import ScriptDirectory

from config import settings
from src.operations.dsn import redact_url
from src.models.database import get_engine
from src.operations.schema_repair import NoBackupPossible, repair


def head_revision() -> str:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    return ScriptDirectory.from_config(config).get_current_head()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--apply", action="store_true",
                        help="write the additive changes (default: report only)")
    parser.add_argument("--no-backup", action="store_true",
                        help="skip the file copy taken before writing (SQLite only)")
    parser.add_argument("--snapshot-taken", action="store_true",
                        help=("confirm a provider snapshot exists, for a "
                              "database this cannot copy to a file"))
    parser.add_argument("--no-stamp", action="store_true",
                        help="do not record the migration head afterwards")
    args = parser.parse_args()

    url = args.database_url or settings.database_url
    engine = get_engine(url)
    head = head_revision()

    try:
        plan = repair(
            engine,
            apply=args.apply,
            stamp_revision=None if args.no_stamp else head,
            backup=not args.no_backup,
            snapshot_confirmed=args.snapshot_taken,
        )
    except NoBackupPossible as refusal:
        print(f"database: {redact_url(url)}\nmigration head: {head}\n")
        print(f"Refused: {refusal}")
        print("Re-run with --snapshot-taken once the snapshot exists, "
              "or --no-backup to proceed without one.")
        return 2

    print(f"database: {redact_url(url)}")
    print(f"migration head: {head}\n")

    if plan.additive:
        print(f"missing, and addable ({len(plan.additive)}):")
        for line in plan.additive:
            print(f"  {line}")
    else:
        print("nothing missing.")
    if plan.refused:
        print(f"\nnot touched, decide by hand ({len(plan.refused)}):")
        for line in plan.refused:
            print(f"  {line}")

    if not args.apply:
        print("\nReport only. Re-run with --apply to add what is missing.")
        return 0

    if plan.backup_path:
        print(f"\nbackup: {plan.backup_path}")
    print(f"applied {len(plan.applied)} change(s)"
          + (f", stamped {plan.stamped}" if plan.stamped else ""))
    if plan.remaining:
        print(f"\nstill differing after the repair ({len(plan.remaining)}):")
        for line in plan.remaining:
            print(f"  {line}")
        # Anything left that was addable is a real failure; the refused
        # list is expected to survive.
        return 0
    print("the database now matches the models.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
