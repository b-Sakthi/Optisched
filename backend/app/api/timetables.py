"""Generating, reviewing, changing and publishing timetables."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.auth import require_admin
from app.models import (
    AcademicTerm,
    ClassSection,
    Faculty,
    PublishedTimetable,
    PublishedTimetableEntry,
    Room,
    Subject,
    TimetableDraft,
)
from app.scheduling.engine import ALGORITHMS
from app.scheduling.problem import Rules
from app.schemas.timetable import Algorithm, TimetableGenerateRequest, TimetablePublishRequest
from app.services import jobs
from app.services.editing import Editor
from app.services.published import chronological, effective_entries, entry_to_dict
from app.services.rules import load_rules, save_rules
from app.services.timetable_service import check_schedule, generate, validation_context

router = APIRouter(tags=["Timetables"])


# -------------------- Rules and algorithms --------------------
class RulesBody(BaseModel):
    max_day_span_minutes: int = Field(ge=0, le=900)
    max_continuous_minutes: int = Field(ge=0, le=600)
    min_rest_minutes: int = Field(ge=5, le=120)
    campus_travel_minutes: int = Field(ge=0, le=240)
    max_block_gap_minutes: int = Field(ge=0, le=60)
    default_lab_block: int = Field(ge=1, le=4)
    default_faculty_periods_per_day: int = Field(ge=0, le=12)
    keep_sections_on_home_campus: bool
    weight_student_gap: int = Field(ge=0, le=100)
    weight_faculty_gap: int = Field(ge=0, le=100)
    weight_section_balance: int = Field(ge=0, le=100)
    weight_faculty_balance: int = Field(ge=0, le=100)
    weight_subject_repeat: int = Field(ge=0, le=100)
    weight_campus_switch: int = Field(ge=0, le=100)
    weight_preference: int = Field(ge=0, le=100)
    weight_late_session: int = Field(ge=0, le=100)
    weight_seat_waste: int = Field(ge=0, le=100)
    late_after: int = Field(ge=0, le=1440)


@router.get("/api/scheduling/rules")
def get_rules(db: Session = Depends(get_db)):
    return {"rules": load_rules(db).to_dict(), "defaults": Rules().to_dict()}


@router.put("/api/scheduling/rules")
def put_rules(
    body: RulesBody, db: Session = Depends(get_db), current_user: dict = Depends(require_admin)
):
    rules = save_rules(db, Rules(**body.model_dump()), current_user.get("user_id"))
    return {"message": "Scheduling rules saved.", "rules": rules.to_dict()}


@router.get("/api/scheduling/algorithms")
def list_algorithms():
    return [{"key": key, **info} for key, info in ALGORITHMS.items()]


# -------------------- Generation --------------------
@router.post("/api/timetable/generate")
def generate_timetable(
    request: TimetableGenerateRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Generate a timetable and wait for the result. Use /api/timetable/jobs for long runs."""
    return generate(db, request)


@router.post("/api/timetable/jobs", status_code=202)
def start_generation(
    request: TimetableGenerateRequest, current_user: dict = Depends(require_admin)
):
    """Generate in the background. The result is saved as a draft."""
    return jobs.start_generate(request, current_user.get("user_id")).view()


class CompareRequest(TimetableGenerateRequest):
    algorithms: list[Algorithm] = Field(
        default=["greedy", "genetic", "annealing", "cpsat", "hybrid"], min_length=1, max_length=6
    )
    runs: int = Field(default=1, ge=1, le=10)


@router.post("/api/timetable/compare", status_code=202)
def start_comparison(request: CompareRequest, current_user: dict = Depends(require_admin)):
    """Run several algorithms on the same data, rules and time budget."""
    algorithms = list(dict.fromkeys(request.algorithms))
    return jobs.start_compare(request, algorithms, request.runs, current_user.get("user_id")).view()


@router.get("/api/timetable/jobs/{job_id}")
def job_status(job_id: str, current_user: dict = Depends(require_admin)):
    return jobs.get(job_id).view()


@router.post("/api/timetable/jobs/{job_id}/stop")
def stop_job(job_id: str, current_user: dict = Depends(require_admin)):
    """Stop early. A generation keeps the best timetable found so far."""
    job = jobs.get(job_id)
    job.stop.set()
    return job.view()


# -------------------- Checking and changing --------------------
class ScheduleBody(BaseModel):
    schedule: list[dict] = Field(min_length=1)


class OptionsBody(ScheduleBody):
    session_key: str


class MoveBody(OptionsBody):
    day: str
    start_time: str
    room_id: int | None = None


@router.post("/api/timetable/check")
def check(body: ScheduleBody, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    """Conflict report and quality of any timetable."""
    editor = Editor(db, body.schedule)
    return {"validation": editor.report(body.schedule), "quality": editor.score(body.schedule)}


@router.post("/api/timetable/move-options")
def move_options(body: OptionsBody, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    """Every time a class could move to, and what stands in the way of the others."""
    return Editor(db, body.schedule).options(body.session_key)


@router.post("/api/timetable/move")
def move(body: MoveBody, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    editor = Editor(db, body.schedule)
    rows = editor.move(body.session_key, body.day, body.start_time, body.room_id)
    return {"schedule": rows, "validation": editor.report(rows), "quality": editor.score(rows)}


# -------------------- Drafts --------------------
class DraftUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    schedule: list[dict] | None = None


def _draft(db: Session, draft_id: int) -> TimetableDraft:
    draft = db.get(TimetableDraft, draft_id)
    if draft is None:
        raise HTTPException(404, detail="Draft not found.")
    return draft


@router.get("/api/timetable/drafts")
def list_drafts(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    drafts = db.query(TimetableDraft).order_by(TimetableDraft.updated_at.desc()).limit(50).all()
    return [
        {
            "id": d.id, "title": d.title, "updated_at": d.updated_at.isoformat(),
            "sections": d.payload.get("sections_scheduled"),
            "sessions": len(d.payload.get("schedule", [])),
            "soft_penalty": (d.payload.get("quality") or {}).get("soft_penalty"),
            "algorithm_name": d.payload.get("algorithm_name"),
            "is_valid": (d.payload.get("validation") or {}).get("is_valid"),
        }
        for d in drafts
    ]


@router.post("/api/timetable/drafts/from-live", status_code=201)
def draft_from_live(db: Session = Depends(get_db), current_user: dict = Depends(require_admin)):
    """An editable copy of everything that is published, for small corrections."""
    rows = chronological([entry_to_dict(e) for e in effective_entries(db)])
    if not rows:
        raise HTTPException(404, detail="Nothing has been published yet.")
    editor = Editor(db, rows)
    payload = {
        "status": "success", "scope": "university", "class_id": None, "department": None,
        "semester": None, "solver_status": "feasible", "algorithm": "manual",
        "algorithm_name": "Copy of the published timetable",
        "working_hours": f"{min(r['start_time'] for r in rows)}-{max(r['end_time'] for r in rows)}",
        "sections_scheduled": len({r["class_id"] for r in rows}),
        "weekly_sessions_scheduled": len(rows), "schedule": rows,
        "validation": editor.report(rows), "quality": editor.score(rows),
        "notes": ["Copied from the published timetable."],
    }
    draft = TimetableDraft(
        title="Published timetable, corrected", payload=payload,
        created_by=current_user.get("user_id"),
    )
    db.add(draft)
    db.commit()
    return {**payload, "draft_id": draft.id, "title": draft.title}


@router.get("/api/timetable/drafts/{draft_id}")
def get_draft(draft_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    draft = _draft(db, draft_id)
    return {**draft.payload, "draft_id": draft.id, "title": draft.title}


@router.put("/api/timetable/drafts/{draft_id}")
def update_draft(
    draft_id: int, body: DraftUpdate, db: Session = Depends(get_db), _: dict = Depends(require_admin)
):
    draft = _draft(db, draft_id)
    if body.title:
        draft.title = body.title.strip()
    if body.schedule:
        editor = Editor(db, body.schedule)
        draft.payload = {
            **draft.payload, "schedule": body.schedule, "edited": True,
            "validation": editor.report(body.schedule), "quality": editor.score(body.schedule),
        }
    db.commit()
    return {**draft.payload, "draft_id": draft.id, "title": draft.title}


@router.delete("/api/timetable/drafts/{draft_id}")
def delete_draft(draft_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    db.delete(_draft(db, draft_id))
    db.commit()
    return {"message": "Draft deleted.", "id": draft_id}


# -------------------- Publishing --------------------
CLASH_WORDS = (
    ("faculty_clashes", "faculty clash(es)"), ("room_clashes", "room clash(es)"),
    ("section_clashes", "section clash(es)"),
    ("eligibility_violations", "eligibility/capacity violation(s)"),
    ("rule_violations", "scheduling rule violation(s)"),
)


@router.post("/api/timetable/publish", status_code=201)
def publish_timetable(
    request: TimetablePublishRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Make a timetable official. Older versions stay in the history."""
    if not request.schedule:
        raise HTTPException(400, detail="Cannot publish an empty timetable schedule.")
    title = request.title.strip()
    if not title:
        raise HTTPException(400, detail="Timetable title cannot be empty.")

    context = validation_context(db)
    report = check_schedule(db, request.schedule, context)
    if not report["is_valid"]:
        summary = ", ".join(f"{report[k]} {words}" for k, words in CLASH_WORDS if report[k])
        example = next(items[0] for items in report["details"].values() if items)
        raise HTTPException(400, detail=(
            f"Cannot publish schedule with unresolved conflicts: {summary}. First problem: {example}."
        ))
    registers = (
        ("class_id", context["sections_map"]), ("faculty_id", context["faculty_map"]),
        ("room_id", context["rooms_map"]), ("subject_id", context["subject_map"]),
    )
    for row in request.schedule:
        for key, register in registers:
            if row.get(key) not in register:
                raise HTTPException(400, detail=(
                    f"Cannot publish schedule: referenced {key} {row.get(key)} does not exist."
                ))

    term = db.query(AcademicTerm).filter(AcademicTerm.is_current.is_(True)).first()
    today = date.today()
    effective = request.effective_from or (max(today, term.start_date) if term else today)

    same_target = (
        db.query(PublishedTimetable)
        .filter_by(scope=request.scope, class_id=request.class_id,
                   department=request.department, semester=request.semester)
        .all()
    )
    version = max((t.version for t in same_target), default=0) + 1

    # Retire what this publication replaces completely. A timetable that still covers other
    # sections stays active for them; see services/published.py.
    sections = {row["class_id"] for row in request.schedule}
    covered: dict[int, set[int]] = defaultdict(set)
    for timetable_id, class_id in (
        db.query(PublishedTimetableEntry.timetable_id, PublishedTimetableEntry.class_id)
        .join(PublishedTimetable, PublishedTimetable.id == PublishedTimetableEntry.timetable_id)
        .filter(PublishedTimetable.is_active.is_(True)).distinct()
    ):
        covered[timetable_id].add(class_id)
    for old in db.query(PublishedTimetable).filter(PublishedTimetable.is_active.is_(True)):
        if old in same_target or (covered[old.id] and covered[old.id] <= sections):
            old.is_active = False
            old.effective_to = effective - timedelta(days=1)

    timetable = PublishedTimetable(
        title=title, version=version, scope=request.scope, class_id=request.class_id,
        department=request.department, semester=request.semester,
        working_hours=request.working_hours, solver_status=request.solver_status,
        solve_time_seconds=request.solve_time_seconds, sections_scheduled=len(sections),
        weekly_sessions_scheduled=len(request.schedule), validation_summary=report,
        notes=request.notes or [], is_active=True,
        published_by=current_user.get("user_id") or "Admin",
        term_id=term.id if term else None, effective_from=effective,
        algorithm=request.algorithm, quality=request.quality,
    )
    db.add(timetable)
    db.flush()
    for row in request.schedule:  # names come from the registers, not from the browser
        section: ClassSection = context["sections_map"][row["class_id"]]
        subject: Subject = context["subject_map"][row["subject_id"]]
        faculty: Faculty = context["faculty_map"][row["faculty_id"]]
        room: Room = context["rooms_map"][row["room_id"]]
        db.add(PublishedTimetableEntry(
            timetable_id=timetable.id, day=row["day"], period=row.get("period", ""),
            start_time=row["start_time"], end_time=row["end_time"],
            class_id=section.id, class_name=section.name, department=section.department,
            semester=section.semester, subject_id=subject.id, subject_code=subject.code,
            subject_name=subject.name, faculty_id=faculty.id, faculty_name=faculty.name,
            room_id=room.id, room_name=room.name, room_type=room.room_type,
            occurrence=row.get("occurrence", 1), campus=room.campus, building=room.building,
            combined_group=row.get("combined_group"), elective_basket=row.get("elective_basket"),
            session_key=row.get("session_key"),
        ))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(400, detail=(
            "Cannot publish schedule: referenced entity does not exist or violates database "
            "constraints."
        )) from exc
    db.refresh(timetable)
    return {
        "status": "success",
        "message": f"Timetable '{timetable.title}' (Version {timetable.version}) published successfully.",
        "id": timetable.id, "title": timetable.title, "version": timetable.version,
        "scope": timetable.scope, "class_id": timetable.class_id, "semester": timetable.semester,
        "department": timetable.department, "sessions_published": len(request.schedule),
        "published_at": timetable.created_at.isoformat(), "is_active": timetable.is_active,
        "warnings": report["curriculum_gaps"],
    }


def _summary(t: PublishedTimetable) -> dict:
    return {
        "id": t.id, "title": t.title, "version": t.version, "scope": t.scope,
        "class_id": t.class_id, "department": t.department, "semester": t.semester,
        "working_hours": t.working_hours, "solver_status": t.solver_status,
        "solve_time_seconds": t.solve_time_seconds, "sections_scheduled": t.sections_scheduled,
        "weekly_sessions_scheduled": t.weekly_sessions_scheduled, "is_active": t.is_active,
        "published_by": t.published_by, "algorithm": t.algorithm, "quality": t.quality,
        "effective_from": t.effective_from.isoformat() if t.effective_from else None,
        "effective_to": t.effective_to.isoformat() if t.effective_to else None,
        "created_at": t.created_at.isoformat(), "published_at": t.created_at.isoformat(),
    }


@router.get("/api/timetable/published")
def list_published_timetables(
    scope: str | None = None, class_id: int | None = None, is_active: bool | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(PublishedTimetable)
    if scope:
        query = query.filter(PublishedTimetable.scope == scope)
    if class_id:
        query = query.filter(PublishedTimetable.class_id == class_id)
    if is_active is not None:
        query = query.filter(PublishedTimetable.is_active.is_(is_active))
    return [_summary(t) for t in query.order_by(PublishedTimetable.created_at.desc()).all()]


@router.get("/api/timetable/live")
def live_timetable(
    class_id: int | None = None, faculty_id: int | None = None, room_id: int | None = None,
    department: str | None = None, db: Session = Depends(get_db),
):
    """The timetable in force right now for a section, a faculty member or a room."""
    rows = [entry_to_dict(e) for e in effective_entries(db)]
    for key, value in (("class_id", class_id), ("faculty_id", faculty_id),
                       ("room_id", room_id), ("department", department)):
        if value is not None:
            rows = [r for r in rows if r[key] == value]
    sources = {r["timetable_id"] for r in rows}
    published = db.query(PublishedTimetable).filter(PublishedTimetable.id.in_(sources)).all() if sources else []
    newest = max(published, key=lambda t: t.created_at, default=None)
    return {
        "status": "success" if rows else "not_published",
        "schedule": chronological(rows),
        "version": newest.version if newest else None,
        "title": newest.title if newest else None,
        "published_at": newest.created_at.isoformat() if newest else None,
        "effective_from": newest.effective_from.isoformat() if newest and newest.effective_from else None,
    }


@router.get("/api/timetable/published/latest")
def get_latest_published_timetable(
    class_id: int | None = None, semester: int | None = None, department: str | None = None,
    db: Session = Depends(get_db),
):
    missing = {
        "status": "not_published",
        "message": "No active published timetable found for the requested criteria.",
        "schedule": [],
    }
    if class_id is not None:
        # The section may have been published on its own or as part of a department.
        entries = [e for e in effective_entries(db) if e.class_id == class_id]
        timetable = db.get(PublishedTimetable, entries[0].timetable_id) if entries else None
    else:
        query = db.query(PublishedTimetable).filter(PublishedTimetable.is_active.is_(True))
        if semester is not None:
            query = query.filter(PublishedTimetable.semester == semester)
        if department is not None:
            query = query.filter(PublishedTimetable.department == department)
        timetable = query.order_by(PublishedTimetable.created_at.desc()).first()
        entries = timetable.entries if timetable else []
    if timetable is None:
        return missing
    return {
        "status": "success", **_summary(timetable), "weekly_sessions_scheduled": len(entries),
        "schedule": chronological([entry_to_dict(e) for e in entries]),
    }


@router.get("/api/timetable/published/{timetable_id}")
def get_published_timetable_by_id(timetable_id: int, db: Session = Depends(get_db)):
    timetable = db.get(PublishedTimetable, timetable_id)
    if timetable is None:
        raise HTTPException(404, detail="Published timetable not found")
    return {
        "status": "success", **_summary(timetable), "notes": timetable.notes,
        "validation": timetable.validation_summary,
        "schedule": chronological([entry_to_dict(e) for e in timetable.entries]),
    }


@router.post("/api/timetable/published/{timetable_id}/restore")
def restore_published(
    timetable_id: int, db: Session = Depends(get_db), current_user: dict = Depends(require_admin)
):
    """Publish an older version again as a new version, after re-checking it."""
    old = db.get(PublishedTimetable, timetable_id)
    if old is None:
        raise HTTPException(404, detail="Published timetable not found")
    return publish_timetable(
        TimetablePublishRequest(
            title=old.title, scope=old.scope, class_id=old.class_id, department=old.department,
            semester=old.semester, working_hours=old.working_hours,
            solver_status=old.solver_status, solve_time_seconds=old.solve_time_seconds,
            schedule=[entry_to_dict(e) for e in old.entries], algorithm=old.algorithm,
            quality=old.quality, notes=[f"Restored from version {old.version}."],
        ),
        db, current_user,
    )


# -------------------- Academic terms --------------------
class TermBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    start_date: date
    end_date: date
    holidays: list[date] = Field(default_factory=list, max_length=200)
    is_current: bool = False


def _term(t: AcademicTerm) -> dict:
    return {
        "id": t.id, "name": t.name, "start_date": t.start_date.isoformat(),
        "end_date": t.end_date.isoformat(), "holidays": t.holidays or [], "is_current": t.is_current,
    }


@router.get("/api/terms")
def list_terms(db: Session = Depends(get_db)):
    return [_term(t) for t in db.query(AcademicTerm).order_by(AcademicTerm.start_date.desc())]


def _save_term(db: Session, term: AcademicTerm, body: TermBody) -> dict:
    if body.end_date <= body.start_date:
        raise HTTPException(400, detail="The term must end after it starts.")
    term.name, term.start_date, term.end_date = body.name.strip(), body.start_date, body.end_date
    term.holidays = sorted({d.isoformat() for d in body.holidays})
    if body.is_current:
        for other in db.query(AcademicTerm).filter(AcademicTerm.is_current.is_(True)):
            other.is_current = False
    term.is_current = body.is_current
    db.add(term)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail=f"A term called '{body.name}' already exists.") from exc
    return _term(term)


@router.post("/api/terms", status_code=201)
def create_term(body: TermBody, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return _save_term(db, AcademicTerm(), body)


@router.put("/api/terms/{term_id}")
def update_term(
    term_id: int, body: TermBody, db: Session = Depends(get_db), _: dict = Depends(require_admin)
):
    term = db.get(AcademicTerm, term_id)
    if term is None:
        raise HTTPException(404, detail="Term not found.")
    return _save_term(db, term, body)


@router.delete("/api/terms/{term_id}")
def delete_term(term_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    term = db.get(AcademicTerm, term_id)
    if term is None:
        raise HTTPException(404, detail="Term not found.")
    db.query(PublishedTimetable).filter(PublishedTimetable.term_id == term_id).update({"term_id": None})
    db.delete(term)
    db.commit()
    return {"message": f"Term '{term.name}' deleted.", "id": term_id}


