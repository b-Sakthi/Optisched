"""Independent timetable validator.

Works only on the finished rows (day, time, room, people), never on the solver's own data,
so a bug in the engine cannot hide itself. It runs after every generation, on every manual
change and again before publishing.
"""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations

from app.scheduling.problem import Rules
from app.services.grid import to_minutes
from app.services.published import joint_id


def _label(row: dict) -> str:
    return f"{row['subject_code']} ({row['start_time']}–{row['end_time']})"


def _overlaps(rows: list[dict]):
    """Pairs of rows that overlap in time on the same day."""
    by_day = defaultdict(list)
    for row in rows:
        by_day[row["day"]].append((to_minutes(row["start_time"]), to_minutes(row["end_time"]), row))
    for day_rows in by_day.values():
        day_rows.sort(key=lambda r: (r[0], r[1]))
        for i, (_, end, row) in enumerate(day_rows):
            for start_b, _, other in day_rows[i + 1:]:
                if start_b >= end:
                    break
                yield row, other


def _same_joint_class(a: dict, b: dict) -> bool:
    key = joint_id(a)
    return key is not None and key == joint_id(b) and a["class_id"] != b["class_id"]


def _group(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return groups


def validate_schedule(
    schedule_rows: list[dict],
    offerings,
    rooms_map: dict,
    faculty_map: dict,
    subject_map: dict,
    faculty_subjects_map: dict[int, set[int]],
    sections_map: dict | None = None,
    blocked_intervals_map: dict[int, list[tuple[str, int, int]]] | None = None,
    rules: Rules | None = None,
    external_rows: list[dict] | None = None,
) -> dict:
    """`external_rows` are other sections' published classes; only clashes that involve at
    least one row of `schedule_rows` are reported."""
    faculty_clashes, room_clashes, section_clashes = [], [], []
    eligibility, rule_violations = [], []
    external = [dict(r, _external=True) for r in (external_rows or [])]
    everything = [*schedule_rows, *external]

    def relevant(a, b):
        return not (a.get("_external") and b.get("_external"))

    # 1. Double bookings, on real clock times
    for rows in _group(everything, "faculty_id").values():
        for a, b in _overlaps(rows):
            if relevant(a, b) and not _same_joint_class(a, b):
                faculty_clashes.append(
                    f"Faculty {a['faculty_name']} double-booked on {a['day']} between "
                    f"{a['start_time']}–{a['end_time']} and {b['start_time']}–{b['end_time']}"
                )
    for rows in _group(everything, "room_id").values():
        for a, b in _overlaps(rows):
            if relevant(a, b) and not _same_joint_class(a, b):
                room_clashes.append(
                    f"Room {a['room_name']} double-booked on {a['day']} between "
                    f"{a['start_time']}–{a['end_time']} and {b['start_time']}–{b['end_time']}"
                )
    for rows in _group(schedule_rows, "class_id").values():
        for a, b in _overlaps(rows):
            basket = a.get("elective_basket")
            if basket and basket == b.get("elective_basket") and a["subject_id"] != b["subject_id"]:
                continue  # parallel electives: each student attends one of them
            section_clashes.append(
                f"Section {a['class_name']} double-booked on {a['day']} between "
                f"{a['start_time']}–{a['end_time']} and {b['start_time']}–{b['end_time']}"
            )

    # 2. Rooms, qualifications and availability
    offering_by_pair = {(o.class_id, o.subject_id): o for o in offerings}
    joint_headcount: dict[tuple, int] = defaultdict(int)

    def headcount(row):
        offering = offering_by_pair.get((row["class_id"], row["subject_id"]))
        if offering is not None and getattr(offering, "expected_students", None):
            return offering.expected_students
        section = (sections_map or {}).get(row["class_id"])
        return (section.student_count or 0) if section is not None else 0

    for row in schedule_rows:
        key = joint_id(row)
        if key:
            joint_headcount[key] += headcount(row)

    checked_rooms = set()
    for row in schedule_rows:
        offering = offering_by_pair.get((row["class_id"], row["subject_id"]))
        if offering is not None and offering.requires_lab:
            if row.get("room_type") != "lab":
                eligibility.append(
                    f"Lab subject {row['subject_code']} scheduled in non-lab room "
                    f"{row['room_name']} ({row.get('room_type')})"
                )
        elif row.get("room_type") == "lab":
            eligibility.append(
                f"Theory subject {row['subject_code']} scheduled in lab room {row['room_name']}"
            )

        if faculty_subjects_map and row["subject_id"] in faculty_subjects_map:
            if row["faculty_id"] not in faculty_subjects_map[row["subject_id"]]:
                eligibility.append(
                    f"Faculty {row['faculty_name']} is not qualified for subject {row['subject_code']}"
                )

        room = rooms_map.get(row["room_id"])
        key = joint_id(row)
        students = joint_headcount[key] if key else headcount(row)
        if room is not None and students and room.capacity < students and key not in checked_rooms:
            if key:
                checked_rooms.add(key)
            who = "joint class" if key else "section"
            eligibility.append(
                f"Room {room.name} capacity ({room.capacity}) is insufficient for {who} "
                f"{row['combined_group'] if key else row['class_name']} ({students} students)"
            )

        for day, start, end in (blocked_intervals_map or {}).get(row["faculty_id"], ()):
            if row["day"].strip().lower() == day and max(to_minutes(row["start_time"]), start) < min(
                to_minutes(row["end_time"]), end
            ):
                faculty_clashes.append(
                    f"Faculty {row['faculty_name']} scheduled during unavailable block on "
                    f"{row['day']} ({row['start_time']}–{row['end_time']})"
                )

    # 3. Institution rules
    if rules is not None:
        rule_violations = _rule_violations(schedule_rows, everything, faculty_map, rooms_map, rules)

    details = {
        "faculty_clashes": faculty_clashes,
        "room_clashes": room_clashes,
        "section_clashes": section_clashes,
        "eligibility_violations": eligibility,
        "rule_violations": rule_violations,
    }
    total = sum(len(v) for v in details.values())
    return {
        "is_valid": total == 0,
        "total_clashes": total,
        **{name: len(items) for name, items in details.items()},
        "details": details,
        "verified": total == 0,
    }


def _rule_violations(schedule_rows, everything, faculty_map, rooms_map, rules: Rules) -> list[str]:
    found = []

    def campus(row):
        room = rooms_map.get(row["room_id"])
        return (getattr(room, "campus", None) if room is not None else None) or row.get("campus") or ""

    def daily(rows):
        by_day = defaultdict(list)
        for row in rows:
            by_day[row["day"]].append(row)
        for day, items in by_day.items():
            if any(not r.get("_external") for r in items):
                yield day, sorted(items, key=lambda r: to_minutes(r["start_time"]))

    people = [("Faculty", "faculty_name", _group(everything, "faculty_id"))]
    people.append(("Section", "class_name", _group(schedule_rows, "class_id")))
    for kind, name_key, groups in people:
        for person_id, rows in groups.items():
            for day, items in daily(rows):
                name = f"{kind} {items[0][name_key]}"
                times = sorted({(to_minutes(r["start_time"]), to_minutes(r["end_time"])) for r in items})
                span = max(e for _, e in times) - times[0][0]
                if rules.max_day_span_minutes and span > rules.max_day_span_minutes:
                    found.append(
                        f"{name} has a {span / 60:.1f}-hour day on {day}; the limit is "
                        f"{rules.max_day_span_minutes / 60:g} hours"
                    )
                if rules.campus_travel_minutes:
                    for a, b in combinations(items, 2):
                        gap = to_minutes(b["start_time"]) - to_minutes(a["end_time"])
                        if campus(a) != campus(b) and 0 <= gap < rules.campus_travel_minutes:
                            found.append(
                                f"{name} has only {gap} minutes to go from {campus(a) or 'main campus'} "
                                f"to {campus(b) or 'main campus'} on {day} after {_label(a)}"
                            )
                if kind != "Faculty":
                    continue
                if rules.max_continuous_minutes:
                    taught, previous = 0, None
                    for start, end in times:
                        if previous is None or start - previous >= rules.min_rest_minutes:
                            taught = 0
                        before, taught = taught, taught + end - start
                        if taught > rules.max_continuous_minutes >= before:
                            found.append(
                                f"{name} teaches more than {rules.max_continuous_minutes / 60:g} hours "
                                f"without a break on {day}"
                            )
                        previous = end
                faculty = faculty_map.get(person_id)
                limit = (
                    getattr(faculty, "max_periods_per_day", None)
                    or rules.default_faculty_periods_per_day
                )
                if limit and len(times) > limit:
                    found.append(f"{name} has {len(times)} periods on {day}; the limit is {limit}")
    return found
