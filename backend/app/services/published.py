"""Reading published timetables.

Several published timetables can be active at once: a department may be published as a
whole and one of its sections re-published later. For every section, the most recent
active publication that contains it is the one in force. Everything that shows or uses the
live timetable goes through `effective_entries`, so all portals agree.
"""

from sqlalchemy.orm import Session

from app.models import PublishedTimetable, PublishedTimetableEntry
from app.schemas.timetable import VALID_DAYS
from app.services.grid import to_minutes

DAY_RANK = {day: i for i, day in enumerate(VALID_DAYS)}


def effective_entries(db: Session, exclude_sections: set[int] | None = None):
    timetables = (
        db.query(PublishedTimetable)
        .filter(PublishedTimetable.is_active.is_(True))
        .order_by(PublishedTimetable.created_at.desc(), PublishedTimetable.id.desc())
        .all()
    )
    claimed: set[int] = set(exclude_sections or ())
    result: list[PublishedTimetableEntry] = []
    if not timetables:
        return result
    by_table: dict[int, list[PublishedTimetableEntry]] = {}
    ids = [t.id for t in timetables]
    for entry in db.query(PublishedTimetableEntry).filter(
        PublishedTimetableEntry.timetable_id.in_(ids)
    ):
        by_table.setdefault(entry.timetable_id, []).append(entry)
    for timetable in timetables:
        entries = by_table.get(timetable.id, [])
        result.extend(e for e in entries if e.class_id not in claimed)
        claimed.update(e.class_id for e in entries)
    return result


def entry_to_dict(e: PublishedTimetableEntry) -> dict:
    return {
        "id": e.id,
        "timetable_id": e.timetable_id,
        "day": e.day,
        "period": e.period,
        "start_time": e.start_time,
        "end_time": e.end_time,
        "class_id": e.class_id,
        "class_name": e.class_name,
        "department": e.department,
        "semester": e.semester,
        "subject_id": e.subject_id,
        "subject_code": e.subject_code,
        "subject_name": e.subject_name,
        "faculty_id": e.faculty_id,
        "faculty_name": e.faculty_name,
        "room_id": e.room_id,
        "room_name": e.room_name,
        "room_type": e.room_type,
        "occurrence": e.occurrence,
        "campus": e.campus,
        "building": e.building,
        "combined_group": e.combined_group,
        "elective_basket": e.elective_basket,
        "session_key": e.session_key,
    }


def chronological(rows: list[dict]) -> list[dict]:
    return sorted(
        rows,
        key=lambda r: (DAY_RANK.get(r["day"], 99), to_minutes(r["start_time"]), r["class_name"]),
    )


def joint_id(row: dict) -> tuple | None:
    """Rows with the same id are one physical class shared by several sections."""
    if not row.get("combined_group"):
        return None
    return (
        row["combined_group"], row["day"], row["start_time"], row["end_time"],
        row.get("faculty_id"), row.get("room_id"),
    )


def physical_classes(rows: list[dict]) -> list[dict]:
    """Collapse joint classes so they are counted once per room or teacher."""
    seen, result = set(), []
    for row in rows:
        key = joint_id(row)
        if key is not None:
            if key in seen:
                continue
            seen.add(key)
        result.append(row)
    return result
