"""OptiSched Phase 4 migration: campuses, joint classes, electives, rules, terms, drafts.

    python migrate_phase4_engine.py --dry-run    show what would change
    python migrate_phase4_engine.py              apply it

Only adds tables, nullable columns and indexes. The API also runs this at startup unless
AUTO_MIGRATE=0 is set.
"""

import argparse

from app.db.migrate import upgrade
from app.db.session import engine

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Apply the OptiSched Phase 4 schema upgrade.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    changes = upgrade(engine, dry_run=args.dry_run)
    print("\n".join(f"  {c}" for c in changes) or "  Nothing to do: the database is up to date.")
    print("Dry run, nothing was changed." if args.dry_run else "Done.")
