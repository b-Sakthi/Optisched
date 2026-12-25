"""Compares the scheduling methods under identical conditions.

    python -m scripts.benchmark --out ../docs/results                  full experiment
    python -m scripts.benchmark --instances small --seconds 5 --runs 2 --out /tmp/quick

Run r of an instance uses its own generated university (data seed 200 + r) and random seed r.
The methods were tuned on data seeds 7 to 9, so no university here was seen before. All methods
get the same university, rules, scoring, time limit and machine, one after the other, so
results can be compared pairwise. Every finished timetable is checked by the independent
validator and scored again from its rows; a difference stops the experiment.

Writes runs.csv (one line per run), history.csv (best result over time), summary.csv,
sections.csv (each section alone, automatic method) and summary.md. An interrupted
experiment continues where it stopped when it is started again with the same --out.
"""

from __future__ import annotations

import argparse
import csv
import os
import platform
import statistics
import sys
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

os.environ.update(TESTING="1", DATABASE_URL="sqlite:///:memory:")

import ortools  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402,F401
from app.db.session import Base  # noqa: E402
from app.models import ClassSection  # noqa: E402
from app.scheduling import SolveOptions, evaluate, hybrid, solve  # noqa: E402
from app.schemas.timetable import TimetableGenerateRequest  # noqa: E402
from app.services.importer import import_files, write_workbook  # noqa: E402
from app.services.problem_builder import build_problem  # noqa: E402
from app.services.timetable_service import build_response, check_schedule  # noqa: E402
from app.services.editing import Editor  # noqa: E402
from scripts.make_dataset import make, make_tight  # noqa: E402

INSTANCES = {
    "small": lambda seed: make("small", seed),
    "medium": lambda seed: make("medium", seed),
    "large": lambda seed: make("large", seed),
    "tight": make_tight,
}
METHODS = {
    "hybrid": "OptiSched hybrid", "cpsat": "CP-SAT (exact)", "annealing": "Simulated annealing",
    "genetic": "Genetic algorithm", "greedy": "Greedy construction",
}
# Parts of the proposed method switched off, to see what each one contributes
VARIANTS = {
    "hybrid-no-polish": ("Hybrid without annealing", {"POLISH_SHARE": 0.0}),
    "hybrid-no-pieces": ("Hybrid without CP-SAT pieces", {"POLISH_SHARE": 1.0}),
    "hybrid-random-pieces": ("Hybrid with random pieces", {"OPERATORS": ("random",)}),
}
NAMES = METHODS | {key: name for key, (name, _) in VARIANTS.items()}


@contextmanager
def settings(values: dict):
    old = {key: getattr(hybrid, key) for key in values}
    for key, value in values.items():
        setattr(hybrid, key, value)
    try:
        yield
    finally:
        for key, value in old.items():
            setattr(hybrid, key, value)


def database(data: dict) -> Session:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    db = Session(engine)
    report = import_files(db, [("data.xlsx", write_workbook(data))], True)
    problems = [e for sheet in report["sheets"] for e in sheet["errors"]]
    if problems:
        raise SystemExit(f"The generated data was not accepted: {problems[:3]}")
    return db


def verify(db, built, solution, request, score) -> dict:
    """The finished rows must be legal and have the score the engine claims."""
    response = build_response(built, solution, request)
    rows = response["schedule"]
    report = check_schedule(db, rows)
    again = Editor(db, rows).score(rows)["soft_penalty"]
    if not report["is_valid"] or again != score["soft_penalty"]:
        raise SystemExit(
            f"{solution.algorithm}: independent check disagrees "
            f"({report['total_clashes']} problems, {again} against {score['soft_penalty']})."
        )
    return response["quality"]


def run_one(db, built, method: str, seconds: float, seed: int) -> tuple[dict, list]:
    algorithm, values = method, {}
    if method in VARIANTS:
        algorithm, values = "hybrid", VARIANTS[method][1]
    with settings(values):
        solution = solve(built.problem, SolveOptions(algorithm, seconds, seed))
    score = evaluate(built.problem, solution.assignment)
    legal = score["hard_violations"] == 0
    request = TimetableGenerateRequest(scope="university")
    quality = verify(db, built, solution, request, score) if legal else {}
    first = next((t for t, hard, _ in solution.history if hard == 0), None)
    row = {
        "method": method, "status": solution.status, "violations": score["hard_violations"],
        "penalty": score["soft_penalty"] if legal else "",
        "seconds": round(solution.seconds, 2),
        "first_legal_seconds": round(first, 2) if first is not None else "",
        "iterations": solution.iterations,
        **{key: count for key, count in score["soft"].items()},
        "seats_filled_percent": quality.get("seat_use_percent", ""),
        "rooms_used": quality.get("rooms_used", ""),
    }
    return row, solution.history


def median(values):
    return round(statistics.median(values), 2) if values else ""


def reached(history, target: float):
    return next((t for t, hard, soft in history if hard == 0 and soft <= target), None)


def summarise(runs: list[dict], histories: dict) -> list[dict]:
    groups = defaultdict(dict)
    for r in runs:
        groups[(r["instance"], r["method"])][r["run"]] = r
    result = []
    for (instance, method), mine in groups.items():
        legal = {n: r for n, r in mine.items() if r["violations"] == 0}
        penalties = [r["penalty"] for r in legal.values()]
        proposed = groups.get((instance, "hybrid"), {})
        both = [(proposed[n], r) for n, r in mine.items() if n in proposed]
        better = sum(
            1 for ours, other in both
            if (ours["violations"], ours["penalty"] or 0) < (other["violations"], other["penalty"] or 0)
        )
        # How long the hybrid needs to be as good as this method is at the end of its time
        catch_up = [
            reached(histories[(instance, n, "hybrid")], r["penalty"])
            for n, r in legal.items() if n in proposed
        ]
        caught = [t for t in catch_up if t is not None]
        gains = [
            100 * (r["penalty"] - proposed[n]["penalty"]) / r["penalty"]
            for n, r in legal.items() if n in proposed and proposed[n]["violations"] == 0 and r["penalty"]
        ]
        result.append({
            "instance": instance, "method": method, "runs": len(mine), "conflict_free": len(legal),
            "penalty_median": median(penalties), "penalty_best": min(penalties, default=""),
            "penalty_worst": max(penalties, default=""),
            "first_legal_median_s": median([r["first_legal_seconds"] for r in legal.values()]),
            "seconds_median": median([r["seconds"] for r in mine.values()]),
            "iterations_median": median([r["iterations"] for r in mine.values()]),
            "seats_filled_median": median([r["seats_filled_percent"] for r in legal.values()]),
            "hybrid_better_in": "" if method == "hybrid" else f"{better} of {len(both)}",
            "hybrid_lower_penalty_percent": "" if method == "hybrid" else median(gains),
            "hybrid_matches_after_s": "" if method == "hybrid" else (
                "" if not catch_up else median(caught) if len(caught) == len(catch_up)
                else f"{len(caught)} of {len(catch_up)} runs"
            ),
        })
    return result


def sections_alone(seconds: float) -> list[dict]:
    """Every section of the medium university by itself, with the automatic method."""
    db = database(make("medium"))
    rows = []
    for section in db.query(ClassSection).order_by(ClassSection.name):
        request = TimetableGenerateRequest(scope="class", class_id=section.id)
        started = time.perf_counter()
        built = build_problem(db, request)
        solution = solve(built.problem, SolveOptions("auto", seconds, 1))
        score = evaluate(built.problem, solution.assignment)
        rows.append({
            "section": section.name, "sections_in_run": len(built.sections),
            "sessions": len(built.problem.events), "method": solution.algorithm,
            "status": solution.status, "violations": score["hard_violations"],
            "penalty": score["soft_penalty"], "seconds": round(time.perf_counter() - started, 2),
        })
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    """Rows of an earlier, interrupted experiment, with their numbers restored."""
    def value(text: str):
        for kind in (int, float):
            try:
                return kind(text)
            except ValueError:
                pass
        return text

    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return [{k: value(v) for k, v in row.items()} for row in csv.DictReader(f)]


def markdown(summary: list[dict], sizes: dict, options, alone: list[dict]) -> str:
    out = [
        f"Machine: {os.cpu_count()} CPU cores, {platform.system()} {platform.machine()}, Python "
        f"{platform.python_version()}, OR-Tools {ortools.__version__}. Time limit "
        f"{options.seconds:g} s per run, {options.runs} runs per method and instance.", "",
    ]
    for instance, size in sizes.items():
        out += [
            f"### {instance.capitalize()}", "", size, "",
            "| Method | Conflict-free runs | Penalty, median (best to worst) | First conflict-free "
            "after | Hybrid better in | Hybrid as good after |",
            "|---|---|---|---|---|---|",
        ]
        rows = [r for r in summary if r["instance"] == instance]
        for r in sorted(rows, key=lambda r: (r["penalty_median"] == "", r["penalty_median"] or 0)):
            spread = (
                f"{r['penalty_median']:g} ({r['penalty_best']} to {r['penalty_worst']})"
                if r["conflict_free"] else "none"
            )
            after = r["hybrid_matches_after_s"]
            out.append(
                f"| {NAMES[r['method']]} | {r['conflict_free']} of {r['runs']} | {spread} | "
                f"{r['first_legal_median_s'] or '–'}{' s' if r['first_legal_median_s'] else ''} | "
                f"{r['hybrid_better_in'] or '–'} | "
                f"{f'{after} s' if isinstance(after, (int, float)) else after or '–'} |"
            )
        out.append("")
    if alone:
        proven = [r for r in alone if r["status"] == "optimal"]
        out += [
            "### One section at a time", "",
            f"{len(alone)} runs with the automatic method: {len(proven)} proven optimal, median "
            f"{median([r['seconds'] for r in alone])} s, slowest "
            f"{max(r['seconds'] for r in alone)} s.", "",
        ]
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--instances", nargs="+", choices=INSTANCES, default=list(INSTANCES))
    parser.add_argument("--methods", nargs="+", choices=METHODS, default=list(METHODS))
    parser.add_argument("--parts-on", nargs="*", choices=INSTANCES, default=["medium", "tight"],
                        help="instances on which parts of the hybrid are also switched off")
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--skip-sections", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)

    runs, history_rows = (read_csv(options.out / n) for n in ("runs.csv", "history.csv"))
    finished = {(r["instance"], r["run"], r["method"]) for r in runs}
    history_rows = [h for h in history_rows if (h["instance"], h["run"], h["method"]) in finished]
    histories, sizes = defaultdict(list), {}
    for h in history_rows:
        histories[(h["instance"], h["run"], h["method"])].append(
            (h["seconds"], h["violations"], h["penalty"])
        )
    for instance in options.instances:
        seen = []
        for run in range(1, options.runs + 1):
            db = database(INSTANCES[instance](200 + run))
            built = build_problem(db, TimetableGenerateRequest(scope="university"))
            p = built.problem
            seen.append((len(built.sections), len(p.events)))
            extra = list(VARIANTS) if instance in options.parts_on else []
            for method in [*options.methods, *extra]:
                if (instance, run, method) in finished:
                    continue
                row, history = run_one(db, built, method, options.seconds, run)
                runs.append({"instance": instance, "run": run, "sessions": len(p.events), **row})
                histories[(instance, run, method)] = history
                history_rows += [
                    {"instance": instance, "run": run, "method": method, "seconds": round(t, 3),
                     "violations": hard, "penalty": soft} for t, hard, soft in history
                ]
                print(f"{instance:7} run {run} {method:21} violations={row['violations']} "
                      f"penalty={row['penalty']} first={row['first_legal_seconds']}", flush=True)
                write_csv(options.out / "history.csv", history_rows)
                write_csv(options.out / "runs.csv", runs)
            db.close()
        sections = sorted({s for s, _ in seen})
        sessions = sorted(n for _, n in seen)
        sizes[instance] = (
            f"{'/'.join(map(str, sections))} sections, {sessions[0]} to {sessions[-1]} weekly sessions."
        )
    summary = summarise(runs, histories)
    write_csv(options.out / "summary.csv", summary)
    alone = [] if options.skip_sections else sections_alone(10)
    write_csv(options.out / "sections.csv", alone)
    text = markdown(summary, sizes, options, alone)
    (options.out / "summary.md").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    sys.exit(main())
