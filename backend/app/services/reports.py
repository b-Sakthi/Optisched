"""Questions the timetable can answer: room use, free people, free rooms, workloads."""

from __future__ import annotations

import os
from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import (
    AcademicTerm,
    Faculty,
    FacultyAvailability,
    PublishedTimetable,
    PublishedTimetableEntry,
    Room,
    TimetableConfig,
)
from app.schemas.timetable import VALID_DAYS
from app.services.grid import DEFAULT_DAYS, to_clock, to_minutes
from app.services.published import effective_entries, entry_to_dict, physical_classes


def now() -> datetime:
    return datetime.now(ZoneInfo(os.getenv("TIMEZONE", "Asia/Kolkata")))


def current_term(db: Session) -> AcademicTerm | None:
    return db.query(AcademicTerm).filter(AcademicTerm.is_current.is_(True)).first()


def _minutes(row: dict) -> int:
    return to_minutes(row["end_time"]) - to_minutes(row["start_time"])


def week_windows(db: Session) -> dict[str, list[tuple[int, int]]]:
    """Teaching periods in use anywhere, merged: day -> [(start, end)]."""
    periods = defaultdict(set)
    configs = db.query(TimetableConfig).filter(TimetableConfig.is_active.is_(True)).all()
    grids = [c.days for c in configs] or [[d.model_dump() for d in DEFAULT_DAYS]]
    for days in grids:
        for d in days:
            for s in d["slots"]:
                periods[d["day"]].add((to_minutes(s["start_time"]), to_minutes(s["end_time"])))
    merged = {}
    for day, spans in periods.items():
        result: list[list[int]] = []
        for start, end in sorted(spans):
            if result and start < result[-1][1]:
                result[-1][1] = max(result[-1][1], end)
            else:
                result.append([start, end])
        merged[day] = [tuple(r) for r in result]
    return merged


# ---------------------------------------------------------------------- classes held
def held_classes(db: Session, start: date, end: date, holidays: set[str]) -> list[tuple[date, dict]]:
    """Every class that was timetabled on a real date, using the version in force that day."""
    timetables = db.query(PublishedTimetable).order_by(PublishedTimetable.created_at.desc()).all()
    entries: dict[int, list[dict]] = defaultdict(list)
    ids = [t.id for t in timetables]
    for e in db.query(PublishedTimetableEntry).filter(PublishedTimetableEntry.timetable_id.in_(ids)):
        entries[e.timetable_id].append(entry_to_dict(e))

    def in_force(t: PublishedTimetable, day: date) -> bool:
        begins = t.effective_from or t.created_at.date()
        if t.effective_to is None and not t.is_active:
            return False  # retired before dates were recorded
        return begins <= day and (t.effective_to is None or day <= t.effective_to)

    result, cache = [], {}
    day = start
    while day <= end:
        if day.isoformat() not in holidays:
            active = tuple(t.id for t in timetables if in_force(t, day))
            if active not in cache:
                claimed, rows = set(), []
                for tid in active:  # newest first
                    rows += [r for r in entries[tid] if r["class_id"] not in claimed]
                    claimed |= {r["class_id"] for r in entries[tid]}
                by_day = defaultdict(list)
                for r in physical_classes(rows):
                    by_day[r["day"]].append(r)
                cache[active] = by_day
            result += [(day, r) for r in cache[active].get(VALID_DAYS[day.weekday()], ())]
        day += timedelta(days=1)
    return result


def _period(db: Session, term_id: int | None, start: date | None, end: date | None):
    term = db.get(AcademicTerm, term_id) if term_id else current_term(db)
    if term_id and term is None:
        raise HTTPException(404, detail="Term not found.")
    today = now().date()
    begins = start or (term.start_date if term else today - timedelta(days=30))
    until = min(end or (term.end_date if term else today), today)
    return term, begins, until, set(term.holidays or []) if term else set()


def room_history(
    db: Session, room_id: int, term_id: int | None = None, semester: int | None = None,
    start: date | None = None, end: date | None = None,
) -> dict:
    """How many classes took place in a room, e.g. LT202 during semester 2."""
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(404, detail="Room not found")
    term, begins, until, holidays = _period(db, term_id, start, end)
    held = [
        (day, r) for day, r in held_classes(db, begins, until, holidays)
        if r["room_id"] == room_id and (semester is None or r["semester"] == semester)
    ]
    groups = defaultdict(lambda: {"periods": 0, "minutes": 0, "last": None})
    for day, r in held:
        g = groups[(r["class_name"], r["subject_code"], r["subject_name"], r["faculty_name"], r["semester"])]
        g["periods"] += 1
        g["minutes"] += _minutes(r)
        g["last"] = day.isoformat()
    months = defaultdict(int)
    for day, _ in held:
        months[day.strftime("%Y-%m")] += 1
    return {
        "room": {"id": room.id, "name": room.name, "capacity": room.capacity, "building": room.building,
                 "campus": room.campus, "room_type": room.room_type},
        "term": term.name if term else None,
        "from": begins.isoformat(), "to": until.isoformat(), "semester": semester,
        "classes_held": len(held),
        "hours": round(sum(_minutes(r) for _, r in held) / 60, 1),
        "days_used": len({d for d, _ in held}),
        "by_month": [{"month": m, "classes": n} for m, n in sorted(months.items())],
        "by_class": [
            {"class_name": k[0], "subject_code": k[1], "subject_name": k[2], "faculty_name": k[3],
             "semester": k[4], "periods": v["periods"], "hours": round(v["minutes"] / 60, 1),
             "last_held": v["last"]}
            for k, v in sorted(groups.items(), key=lambda kv: -kv[1]["periods"])
        ],
    }


# ---------------------------------------------------------------------- utilisation
def room_utilisation(db: Session) -> dict:
    windows = week_windows(db)
    open_minutes = sum(e - s for spans in windows.values() for s, e in spans)
    rows = physical_classes([entry_to_dict(e) for e in effective_entries(db)])
    booked, periods = defaultdict(int), defaultdict(int)
    heat = defaultdict(int)
    for r in rows:
        booked[r["room_id"]] += _minutes(r)
        periods[r["room_id"]] += 1
        heat[(r["day"], r["start_time"])] += 1
    rooms = db.query(Room).filter(Room.is_active.is_(True)).order_by(Room.name).all()
    table = [
        {"id": r.id, "name": r.name, "room_type": r.room_type, "capacity": r.capacity,
         "campus": r.campus, "building": r.building, "periods_per_week": periods[r.id],
         "hours_per_week": round(booked[r.id] / 60, 1),
         "percent": round(100 * booked[r.id] / open_minutes, 1) if open_minutes else 0}
        for r in rooms
    ]
    starts = sorted({to_clock(s) for spans in windows.values() for s, _ in spans})
    return {
        "open_hours_per_week": round(open_minutes / 60, 1),
        "average_percent": round(sum(t["percent"] for t in table) / len(table), 1) if table else 0,
        "rooms": table,
        "busy_by_time": {
            "days": [d for d in VALID_DAYS if d in windows], "times": starts,
            "counts": [[heat[(d, t)] for t in starts] for d in VALID_DAYS if d in windows],
            "rooms": len(rooms),
        },
    }


def faculty_workload(db: Session) -> list[dict]:
    rows = physical_classes([entry_to_dict(e) for e in effective_entries(db)])
    by_faculty = defaultdict(list)
    for r in rows:
        by_faculty[r["faculty_id"]].append(r)
    result = []
    for f in db.query(Faculty).filter(Faculty.is_active.is_(True)).order_by(Faculty.name):
        mine = by_faculty[f.id]
        per_day = defaultdict(int)
        for r in mine:
            per_day[r["day"]] += 1
        result.append({
            "id": f.id, "employee_id": f.employee_id, "name": f.name, "department": f.department,
            "periods_per_week": len(mine), "hours_per_week": round(sum(map(_minutes, mine)) / 60, 1),
            "teaching_days": len(per_day), "busiest_day_periods": max(per_day.values(), default=0),
            "campuses": sorted({r["campus"] for r in mine if r["campus"]}),
            "limit_per_week": f.max_periods_per_week,
            "per_day": {d: per_day.get(d, 0) for d in VALID_DAYS[:6]},
        })
    return result


# ---------------------------------------------------------------------- who is free
def _moment(db: Session, day: str | None, time: str | None, minutes: int):
    moment = now()
    if day is None:
        day, on = VALID_DAYS[moment.weekday()], moment.date()
    else:
        match = next((d for d in VALID_DAYS if d.lower() == day.lower()), None)
        if match is None:
            raise HTTPException(400, detail=f"'{day}' is not a weekday.")
        day, on = match, None
    start = to_minutes(time) if time else moment.hour * 60 + moment.minute
    note = None
    if on:
        term = current_term(db)
        if term and on.isoformat() in (term.holidays or []):
            note = "Today is a holiday, so no classes are running."
        elif term and not term.start_date <= on <= term.end_date:
            note = f"Today is outside {term.name}, so no classes are running."
    return day, start, start + minutes, note


def free_faculty(
    db: Session, day: str | None = None, time: str | None = None, minutes: int = 60,
    department: str | None = None,
) -> dict:
    day, start, end, note = _moment(db, day, time, minutes)
    busy, later = {}, defaultdict(list)
    if note is None:
        for e in effective_entries(db):
            if e.day != day:
                continue
            s, f = to_minutes(e.start_time), to_minutes(e.end_time)
            if s < end and f > start:
                if e.faculty_id not in busy or f > busy[e.faculty_id][1]:
                    busy[e.faculty_id] = (f"{e.subject_code} · {e.class_name} · {e.room_name}", f)
            elif s >= end:
                later[e.faculty_id].append((s, e))
    blocked = {}
    for a in db.query(FacultyAvailability).filter_by(day=day, is_available=False):
        if to_minutes(a.start_time) < end and to_minutes(a.end_time) > start:
            blocked[a.faculty_id] = a.reason or "Unavailable"
    free, occupied = [], []
    query = db.query(Faculty).filter(Faculty.is_active.is_(True)).order_by(Faculty.name)
    if department:
        query = query.filter(Faculty.department == department)
    for f in query:
        person = {"id": f.id, "employee_id": f.employee_id, "name": f.name,
                  "department": f.department, "email": f.email}
        if f.id in busy:
            occupied.append({**person, "reason": busy[f.id][0], "until": to_clock(busy[f.id][1])})
        elif f.id in blocked:
            occupied.append({**person, "reason": blocked[f.id], "until": None})
        else:
            upcoming = min(later[f.id], key=lambda x: x[0], default=None)
            free.append({
                **person, "free_until": to_clock(upcoming[0]) if upcoming else None,
                "next_class": f"{upcoming[1].subject_code} in {upcoming[1].room_name}" if upcoming else None,
            })
    return {"day": day, "from": to_clock(start), "to": to_clock(min(end, 1439)), "note": note,
            "free": free, "busy": occupied}


def free_rooms(
    db: Session, day: str | None = None, time: str | None = None, minutes: int = 60,
    capacity: int = 0, room_type: str | None = None,
) -> dict:
    day, start, end, note = _moment(db, day, time, minutes)
    taken = set() if note else {
        e.room_id for e in effective_entries(db)
        if e.day == day and to_minutes(e.start_time) < end and to_minutes(e.end_time) > start
    }
    rooms = [
        {"id": r.id, "name": r.name, "room_type": r.room_type, "capacity": r.capacity,
         "building": r.building, "campus": r.campus}
        for r in db.query(Room).filter(Room.is_active.is_(True)).order_by(Room.capacity, Room.name)
        if r.id not in taken and r.capacity >= capacity and (not room_type or r.room_type == room_type)
    ]
    return {"day": day, "from": to_clock(start), "to": to_clock(min(end, 1439)), "note": note, "rooms": rooms}


def meeting_slots(db: Session, faculty_ids: list[int], minutes: int) -> dict:
    """Times in the week when everyone (or almost everyone) in the list is free."""
    people = {f.id: f.name for f in db.query(Faculty).filter(Faculty.id.in_(faculty_ids))}
    if not people:
        raise HTTPException(400, detail="Choose at least one faculty member.")
    busy: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
    for e in effective_entries(db):
        if e.faculty_id in people:
            busy[e.day].append((to_minutes(e.start_time), to_minutes(e.end_time), e.faculty_id))
    for a in db.query(FacultyAvailability).filter(
        FacultyAvailability.faculty_id.in_(people), FacultyAvailability.is_available.is_(False)
    ):
        busy[a.day].append((to_minutes(a.start_time), to_minutes(a.end_time), a.faculty_id))
    options = []
    for day, spans in week_windows(db).items():
        opens, closes = spans[0][0], spans[-1][1]
        for start in range(opens, closes - minutes + 1, 30):
            away = {who for s, e, who in busy[day] if s < start + minutes and e > start}
            options.append({
                "day": day, "start_time": to_clock(start), "end_time": to_clock(start + minutes),
                "free": len(people) - len(away), "total": len(people),
                "missing": sorted(people[w] for w in away),
            })
    options.sort(key=lambda o: (-o["free"], VALID_DAYS.index(o["day"]), o["start_time"]))
    return {"minutes": minutes, "people": sorted(people.values()), "options": options[:40]}


