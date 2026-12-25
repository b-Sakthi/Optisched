"""Reports and downloads."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.auth import require_admin, require_faculty_or_admin
from app.models import ClassSection, Faculty
from app.services import reports
from app.services.export import (
    XLSX,
    calendar,
    download,
    table_response,
    timetable_workbook,
)
from app.services.importer import import_files, write_workbook
from app.services.published import chronological, effective_entries, entry_to_dict

router = APIRouter()
Format = Literal["json", "csv", "xlsx"]
MAX_UPLOAD = 10 * 1024 * 1024


# -------------------- Rooms --------------------
@router.get("/api/reports/room-history", tags=["Reports"])
def room_history(
    room_id: int, term_id: int | None = None, semester: int | None = Query(None, ge=1, le=8),
    start: date | None = None, end: date | None = None, format: Format = "json",
    db: Session = Depends(get_db), _: dict = Depends(require_faculty_or_admin),
):
    """How many classes took place in a room, e.g. "LT202 in semester 2"."""
    data = reports.room_history(db, room_id, term_id, semester, start, end)
    if format == "json":
        return data
    return table_response(
        ["Section", "Semester", "Code", "Subject", "Faculty", "Classes held", "Hours", "Last held"],
        [[r["class_name"], r["semester"], r["subject_code"], r["subject_name"], r["faculty_name"],
          r["periods"], r["hours"], r["last_held"]] for r in data["by_class"]],
        f"{data['room']['name']} classes {data['from']} to {data['to']}", format,
    )


@router.get("/api/reports/room-utilisation", tags=["Reports"])
def room_utilisation(
    format: Format = "json", db: Session = Depends(get_db), _: dict = Depends(require_faculty_or_admin)
):
    data = reports.room_utilisation(db)
    if format == "json":
        return data
    return table_response(
        ["Room", "Type", "Capacity", "Campus", "Building", "Periods a week", "Hours a week", "Use %"],
        [[r["name"], r["room_type"], r["capacity"], r["campus"], r["building"], r["periods_per_week"],
          r["hours_per_week"], r["percent"]] for r in data["rooms"]],
        "Room utilisation", format,
    )


@router.get("/api/reports/free-rooms", tags=["Reports"])
def free_rooms(
    day: str | None = None, time: str | None = None, minutes: int = Query(60, ge=5, le=600),
    capacity: int = Query(0, ge=0), room_type: str | None = None, db: Session = Depends(get_db),
    _: dict = Depends(require_faculty_or_admin),
):
    return reports.free_rooms(db, day, time, minutes, capacity, room_type)


# -------------------- Faculty --------------------
@router.get("/api/reports/faculty-workload", tags=["Reports"])
def faculty_workload(
    format: Format = "json", db: Session = Depends(get_db), _: dict = Depends(require_admin)
):
    data = reports.faculty_workload(db)
    if format == "json":
        return data
    return table_response(
        ["Employee ID", "Name", "Department", "Periods a week", "Weekly limit", "Hours a week",
         "Teaching days", "Most periods in a day", "Campuses"],
        [[r["employee_id"], r["name"], r["department"], r["periods_per_week"], r["limit_per_week"],
          r["hours_per_week"], r["teaching_days"], r["busiest_day_periods"], ", ".join(r["campuses"])]
         for r in data],
        "Faculty workload", format,
    )


@router.get("/api/reports/free-faculty", tags=["Reports"])
def free_faculty(
    day: str | None = None, time: str | None = None, minutes: int = Query(60, ge=5, le=600),
    department: str | None = None, format: Format = "json", db: Session = Depends(get_db),
    _: dict = Depends(require_faculty_or_admin),
):
    """Who is free right now (or at a given day and time)?"""
    data = reports.free_faculty(db, day, time, minutes, department)
    if format == "json":
        return data
    return table_response(
        ["Employee ID", "Name", "Department", "Email", "Free until", "Next class"],
        [[r["employee_id"], r["name"], r["department"], r["email"], r["free_until"] or "End of day",
          r["next_class"]] for r in data["free"]],
        f"Free faculty {data['day']} {data['from'].replace(':', '')}-{data['to'].replace(':', '')}", format,
    )


class MeetingBody(BaseModel):
    faculty_ids: list[int] = Field(min_length=1, max_length=200)
    minutes: int = Field(default=60, ge=15, le=300)


@router.post("/api/reports/meeting-slots", tags=["Reports"])
def meeting_slots(
    body: MeetingBody, db: Session = Depends(get_db), _: dict = Depends(require_faculty_or_admin)
):
    return reports.meeting_slots(db, body.faculty_ids, body.minutes)


# -------------------- Timetable downloads --------------------
class ExportBody(BaseModel):
    schedule: list[dict] = Field(min_length=1)
    title: str = "Timetable"


@router.post("/api/timetable/export.xlsx", tags=["Downloads"])
def export_schedule(body: ExportBody, _: dict = Depends(require_admin)):
    """A draft or published timetable as an Excel workbook."""
    return download(timetable_workbook(chronological(body.schedule), body.title), f"{body.title}.xlsx", XLSX)


def _live(db: Session, class_id: int | None, faculty_id: int | None) -> tuple[list[dict], str]:
    rows = [entry_to_dict(e) for e in effective_entries(db)]
    if class_id is not None:
        section = db.get(ClassSection, class_id)
        rows, name = [r for r in rows if r["class_id"] == class_id], section.name if section else ""
    elif faculty_id is not None:
        person = db.get(Faculty, faculty_id)
        rows, name = [r for r in rows if r["faculty_id"] == faculty_id], person.name if person else ""
    else:
        name = "University timetable"
    if not rows:
        raise HTTPException(404, detail="There is no published timetable to download yet.")
    return chronological(rows), name


@router.get("/api/timetable/live.xlsx", tags=["Downloads"])
def live_workbook(
    class_id: int | None = None, faculty_id: int | None = None, db: Session = Depends(get_db)
):
    rows, name = _live(db, class_id, faculty_id)
    views = ("section",) if class_id else ("faculty",) if faculty_id else ("section", "faculty", "room")
    return download(timetable_workbook(rows, name, views), f"{name}.xlsx", XLSX)


@router.get("/api/timetable/live.ics", tags=["Downloads"])
def live_calendar(
    class_id: int | None = None, faculty_id: int | None = None, db: Session = Depends(get_db)
):
    """Weekly classes for a phone or desktop calendar, until the end of the current term."""
    if class_id is None and faculty_id is None:
        raise HTTPException(400, detail="Choose a section or a faculty member.")
    rows, name = _live(db, class_id, faculty_id)
    if faculty_id is not None:
        from app.services.published import physical_classes

        rows = physical_classes(rows)
    term, today = reports.current_term(db), reports.now().date()
    start = max(today, term.start_date) if term else today
    end = term.end_date if term and term.end_date > start else start + timedelta(weeks=18)
    content = calendar(rows, f"{name} timetable", start, end, (term.holidays or []) if term else [])
    return download(content, f"{name}.ics", "text/calendar; charset=utf-8")


# -------------------- Importing --------------------
@router.get("/api/import/template.xlsx", tags=["Import"])
def import_template(_: dict = Depends(require_admin)):
    return download(write_workbook(), "OptiSched data template.xlsx", XLSX)


@router.post("/api/import/workbook", tags=["Import"])
def import_workbook(
    files: list[UploadFile] = File(...), commit: bool = False, db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """Preview (default) or save a whole dataset from Excel and CSV files."""
    contents = []
    for upload in files:
        data = upload.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, detail=f"'{upload.filename}' is larger than 10 MB.")
        contents.append((upload.filename or "file", data))
    try:
        return import_files(db, contents, commit)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
