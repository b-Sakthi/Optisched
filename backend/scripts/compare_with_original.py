"""Runs the project's first solver (branch master, 644c78a) and the new engine on the same data.

    git worktree add /tmp/original 644c78a
    python -m scripts.compare_with_original /tmp/original --out ../docs/results/original.json

Both read the same SQLite file, holding the team's original sample data (Sample_Dataset/*.csv).
The first solver knows fewer rules (no lab blocks, campuses, day length or rest), so its
timetable is scored twice: for double bookings, which it does promise to avoid, and for the
institution rules it was never told about.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ORIGINAL = """
import json, sys, time
sys.path.insert(0, ".")
from fastapi.testclient import TestClient
from app.main import app
from app.core.auth import get_current_user
app.dependency_overrides[get_current_user] = lambda: {
    "user_id": "1", "email": "a@example.edu", "role": "admin", "name": "A"}
started = time.perf_counter()
response = TestClient(app).post("/api/timetable/generate",
    json={"scope": "university", "max_time_seconds": int(sys.argv[1])})
json.dump({"code": response.status_code, "seconds": time.perf_counter() - started,
           "body": response.json()}, open(sys.argv[2], "w"))
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("original", type=Path, help="checkout of the original code")
    parser.add_argument("--data", choices=["sample", "university"], default="sample")
    parser.add_argument("--seconds", type=int, nargs="+", default=[10, 30, 60])
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    folder = Path(tempfile.mkdtemp())
    os.environ.update(TESTING="1", DATABASE_URL=f"sqlite:///{folder / 'data.db'}")

    from app.db.session import Base, SessionLocal, engine
    from app.main import SAMPLE_DIR
    from app.models import Faculty
    from app.schemas.timetable import TimetableGenerateRequest
    from app.services.editing import Editor
    from app.services.importer import import_files
    from app.services.timetable_service import check_schedule, generate

    Base.metadata.create_all(engine)
    db = SessionLocal()
    files = (sorted(SAMPLE_DIR.glob("*.csv")) if options.data == "sample"
             else [SAMPLE_DIR / "OptiSched_Demo_Dataset.xlsx"])
    import_files(db, [(p.name, p.read_bytes()) for p in files], True)
    if options.data == "sample":  # it gives some teachers more periods than their own limits
        db.query(Faculty).update({"max_periods_per_week": None, "max_periods_per_day": None})
        db.commit()

    def describe(name, limit, seconds, rows):
        report = check_schedule(db, rows)
        score = Editor(db, rows).score(rows)
        return {
            "method": name, "limit_seconds": limit, "seconds": round(seconds, 2),
            "periods": len(rows),
            "double_bookings": sum(report[k] for k in ("faculty_clashes", "room_clashes", "section_clashes")),
            "wrong_room_or_teacher": report["eligibility_violations"],
            "institution_rules_broken": report["rule_violations"],
            "penalty": score["soft_penalty"],
            **{s["key"]: s["count"] for s in score["soft"]},
        }

    results = []
    for limit in options.seconds:
        out = folder / "out.json"
        subprocess.run([sys.executable, "-W", "ignore", "-c", ORIGINAL, str(limit), str(out)],
                       cwd=options.original / "backend", check=True)
        original = json.loads(out.read_text())
        if original["code"] == 200:
            body = original["body"]
            entry = describe("Original solver", limit, original["seconds"], body["schedule"])
            entry["status"] = body.get("solver_status")
        else:
            entry = {"method": "Original solver", "limit_seconds": limit,
                     "seconds": round(original["seconds"], 2), "error": original["body"]["detail"]}
        results.append(entry)
        print(entry, flush=True)
        started = time.perf_counter()
        new = generate(db, TimetableGenerateRequest(scope="university", max_time_seconds=limit))
        entry = describe("OptiSched engine", limit, time.perf_counter() - started, new["schedule"])
        entry["status"] = new["solver_status"]
        results.append(entry)
        print(entry, flush=True)
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(json.dumps(results, indent=1) + "\n")


if __name__ == "__main__":
    main()
