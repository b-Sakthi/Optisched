"""Generate, score and check timetables. Shared by the API, background jobs and scripts."""

from __future__ import annotations

from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import (
    ClassSection,
    CourseOffering,
    Faculty,
    FacultyAvailability,
    FacultySubject,
    Room,
    Subject,
)
from app.scheduling import Solution, SolveOptions, evaluate, solve
from app.scheduling.engine import ALGORITHMS, explain_infeasible
from app.scheduling.evaluate import HARD_NAMES, SOFT_NAMES
from app.schemas.timetable import TimetableGenerateRequest
from app.services.grid import to_minutes
from app.services.problem_builder import Built, build_problem, solution_rows
from app.services.published import chronological, effective_entries, entry_to_dict, physical_classes
from app.services.rules import load_rules
from app.services.validator import validate_schedule


def quality_report(built: Built, solution: Solution, rows: list[dict]) -> dict:
    """Plain, countable facts about the timetable. Lower is better except seat use."""
    scored = evaluate(built.problem, solution.assignment)
    capacity = {r.id: r.capacity for r in built.rooms}
    seats = students = 0
    p = built.problem
    for event in p.events:
        value = solution.assignment[event.id]
        if value is None:
            continue
        for part, class_id in zip(p.groups[event.group].parts, value[1]):
            if part.headcount:
                seats += p.room_classes[class_id].capacity
                students += part.headcount
    used_rooms = {r["room_id"] for r in rows}
    return {
        "hard_violations": scored["hard_violations"],
        "soft_penalty": scored["soft_penalty"],
        "hard": [{"key": k, "label": HARD_NAMES[k], "count": n} for k, n in scored["hard"].items()],
        "soft": [{"key": k, "label": SOFT_NAMES[k], "count": n} for k, n in scored["soft"].items()],
        "seat_use_percent": round(100 * students / seats, 1) if seats else None,
        "rooms_used": len(used_rooms),
        "rooms_available": len(capacity),
    }


def run_solver(
    built: Built, algorithm: str, seconds: float, seed: int = 1, on_progress=None
) -> Solution:
    solution = solve(built.problem, SolveOptions(algorithm, seconds, seed, on_progress))
    return solution


def reject_unsolved(built: Built, solution: Solution, seconds: float) -> None:
    if solution.status == "infeasible":
        reasons = explain_infeasible(built.problem)
        hint = (
            f"It becomes possible if you relax {' or '.join(reasons)} in Scheduling rules."
            if reasons
            else "Verify room availability, faculty schedules, or reduce required weekly periods."
        )
        raise HTTPException(409, detail=(
            "No feasible timetable exists (Solver status: INFEASIBLE). The rules cannot all be "
            f"satisfied with the current academic data. {hint}"
        ))
    if solution.status == "unknown":
        name = ALGORITHMS[solution.algorithm]["name"]
        left = evaluate(built.problem, solution.assignment)["hard_violations"]
        found = f" The best attempt still broke {left} hard rule(s)." if solution.history else ""
        raise HTTPException(409, detail=(
            f"{name} did not find a conflict-free timetable within {seconds:g} seconds.{found} "
            "Allow more time, use the automatic method, or check tight resources such as labs."
        ))


def build_response(built: Built, solution: Solution, request: TimetableGenerateRequest) -> dict:
    rows = chronological(solution_rows(built, solution))
    if len(rows) != built.required_periods:
        raise HTTPException(500, detail=(
            f"Integrity check failed: {built.required_periods} weekly period(s) required by "
            f"curriculum, but solver only scheduled {len(rows)} period(s)."
        ))
    report = validate_schedule(
        rows, built.offerings, {r.id: r for r in built.rooms}, built.faculty_map,
        built.subject_map, built.qualified, built.section_map, built.blocked,
        built.rules, built.external_rows,
    )
    if not report["is_valid"]:
        first = next(items[0] for items in report["details"].values() if items)
        raise HTTPException(500, detail=(
            f"Independent validation rejected generated timetable: {report['total_clashes']} "
            f"problem(s), for example: {first}."
        ))

    span = f"{min(r['start_time'] for r in rows)}-{max(r['end_time'] for r in rows)}"
    notes = [
        f"Working hours active: {built.working_hours}.",
        f"Scheduled session window: {span}.",
        f"{ALGORITHMS[solution.algorithm]['name']} finished in {solution.seconds:.2f}s with status "
        f"{solution.status.upper()}.",
        *built.notes,
    ]
    if built.external_rows:
        others = len({r["class_id"] for r in built.external_rows})
        notes.append(f"Kept clear of the published timetables of {others} other section(s).")
    if built.default_semesters:
        notes.append(
            "Standard default hours used for semester(s) "
            + ", ".join(map(str, built.default_semesters))
            + " because no timing grid has been saved."
        )
    return {
        "status": "success",
        "solver_status": solution.status,
        "algorithm": solution.algorithm,
        "algorithm_name": ALGORITHMS[solution.algorithm]["name"],
        "iterations": solution.iterations,
        "solve_time_seconds": round(solution.seconds, 3),
        "required_sessions_count": built.required_periods,
        "scheduled_sessions_count": len(rows),
        "scope": request.scope,
        "class_id": request.class_id,
        "department": request.department,
        "semester": request.semester,
        "working_hours": built.working_hours,
        "scheduled_span": span,
        "configuration_status": built.configuration_status,
        "is_custom_configured": built.configuration_status == "saved",
        "configured_semesters": built.configured_semesters,
        "unconfigured_semesters": built.default_semesters,
        "sections_scheduled": len(built.sections),
        "section_ids": [s.id for s in built.sections],
        "weekly_sessions_scheduled": len(rows),
        "schedule": rows,
        "validation": report,
        "quality": quality_report(built, solution, rows),
        "notes": notes,
    }


def generate(db: Session, request: TimetableGenerateRequest, on_progress=None) -> dict:
    built = build_problem(db, request)
    solution = run_solver(
        built, request.algorithm, request.max_time_seconds, request.seed, on_progress
    )
    reject_unsolved(built, solution, request.max_time_seconds)
    return build_response(built, solution, request)


# ---------------------------------------------------------------------- checking
def validation_context(db: Session) -> dict:
    blocked: dict[int, list] = defaultdict(list)
    for a in db.query(FacultyAvailability).filter(FacultyAvailability.is_available.is_(False)):
        blocked[a.faculty_id].append(
            (a.day.strip().lower(), to_minutes(a.start_time), to_minutes(a.end_time))
        )
    qualified: dict[int, set[int]] = defaultdict(set)
    for row in db.query(FacultySubject):
        qualified[row.subject_id].add(row.faculty_id)
    return {
        "offerings": db.query(CourseOffering).all(),
        "rooms_map": {r.id: r for r in db.query(Room)},
        "faculty_map": {f.id: f for f in db.query(Faculty)},
        "subject_map": {s.id: s for s in db.query(Subject)},
        "faculty_subjects_map": dict(qualified),
        "sections_map": {s.id: s for s in db.query(ClassSection)},
        "blocked_intervals_map": dict(blocked),
        "rules": load_rules(db),
    }


def check_schedule(db: Session, rows: list[dict], context: dict | None = None) -> dict:
    """Validate rows on their own and against every other published section."""
    context = context or validation_context(db)
    sections = {r["class_id"] for r in rows}
    external = [entry_to_dict(e) for e in effective_entries(db, exclude_sections=sections)]
    report = validate_schedule(rows, external_rows=external, **context)

    placed: dict[tuple, int] = defaultdict(int)
    for row in rows:
        placed[(row["class_id"], row["subject_id"])] += 1
    missing = []
    for o in context["offerings"]:
        if o.class_id in sections and placed[(o.class_id, o.subject_id)] != o.weekly_periods:
            section = context["sections_map"][o.class_id]
            subject = context["subject_map"][o.subject_id]
            missing.append(
                f"{section.name}: {subject.code} has {placed[(o.class_id, o.subject_id)]} of "
                f"{o.weekly_periods} weekly periods"
            )
    report["curriculum_gaps"] = missing
    return report


__all__ = [
    "build_problem", "build_response", "check_schedule", "generate", "physical_classes",
    "quality_report", "run_solver", "validation_context",
]
