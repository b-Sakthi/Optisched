"""Scores finished timetable rows with the engine's own definitions.

Used after a manual change, when there is no solver result to read the score from.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from types import SimpleNamespace

from app.scheduling.evaluate import SOFT_NAMES, day_terms, weigh_soft
from app.scheduling.problem import DAYS, Person, Problem, Rules
from app.services.grid import to_minutes
from app.services.published import physical_classes


def sessions_of(rows: list[dict]) -> list[list[dict]]:
    """Group period rows into sessions: consecutive periods of one course on one day."""
    groups = defaultdict(list)
    for row in rows:
        key = row.get("session_key") or f"{row['class_id']}-{row['subject_id']}-{row['day']}-{row['start_time']}"
        groups[(row["class_id"], row["subject_id"], row["day"], key)].append(row)
    return [sorted(g, key=lambda r: to_minutes(r["start_time"])) for g in groups.values()]


def count_late(sessions: list[list[dict]], late_after: int) -> int:
    """Late classes, where parallel electives and joint classes count as the one event they are."""
    parent: dict = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x

    for session in sessions:
        first = session[0]
        if to_minutes(session[-1]["end_time"]) <= late_after:
            continue
        when = (first["day"], first["start_time"])
        choice = first.get("elective_basket") or first["subject_id"]
        parent[find(("section", first["class_id"], choice, *when))] = find(
            ("faculty", first["faculty_id"], *when)
        )
    return len({find(x) for x in list(parent)})


def score_rows(rows: list[dict], rules: Rules, grids: dict[int, list[dict]], preferred: dict,
               rooms_map: dict, headcounts: dict) -> dict:
    """Soft-constraint counts for the rows. `grids` maps section id to its weekly periods."""
    counts: Counter = Counter()
    persons, days, reference_votes = {}, defaultdict(dict), defaultdict(Counter)

    def person(kind, ref_id, name):
        key = (kind, ref_id)
        if key not in persons:
            persons[key] = Person(len(persons), kind, ref_id, name)
        return persons[key]

    seats = students = 0
    seen_joint = set()
    sessions = sessions_of(rows)
    counts["late_sessions"] = count_late(sessions, rules.late_after)
    for session in sessions:
        first, last = session[0], session[-1]
        start, end = to_minutes(first["start_time"]), to_minutes(last["end_time"])
        day = DAYS.index(first["day"])
        room = rooms_map.get(first["room_id"])
        campus = (getattr(room, "campus", None) if room else None) or ""
        periods = tuple((to_minutes(r["start_time"]), to_minutes(r["end_time"])) for r in session)
        section = person("section", first["class_id"], first["class_name"])
        teacher = person("faculty", first["faculty_id"], first["faculty_name"])
        basket = first.get("elective_basket")
        tag = hash(basket) & 0xFFFFFFF if basket else first["subject_id"]
        section_key = (start, basket or first["subject_id"])
        known = days[(section.id, day)].get(section_key)
        if known is None:
            section.weekly_periods += len(periods)
            known = (start, end, (), tag, periods)
        campuses = tuple(sorted({*known[2], campus}))
        days[(section.id, day)][section_key] = (start, end, campuses, tag, periods)
        joint = (first["faculty_id"], day, start)
        if joint not in seen_joint:
            seen_joint.add(joint)
            days[(teacher.id, day)][(start, 0)] = (start, end, (campus,), tag, periods)
            teacher.weekly_periods += len(periods)
            reference_votes[teacher.id][first["class_id"]] += len(periods)
            count = headcounts.get((first["faculty_id"], day, start), 0)
            if room is not None and count:
                seats += room.capacity
                students += count
                counts["seat_waste"] += Problem.seat_waste(
                    SimpleNamespace(room_classes=[room]), SimpleNamespace(headcount=count), 0
                )
            windows = preferred.get(first["faculty_id"])
            if windows and not any(d == day and s <= start and end <= e for d, s, e in windows):
                counts["outside_preference"] += 1

    def grid(section_id):
        by_day = defaultdict(list)
        for slot in grids.get(section_id, ()):
            by_day[DAYS.index(slot["day"])].append((slot["start_minute"], slot["end_minute"]))
        return {d: sorted(p) for d, p in by_day.items()}

    by_id = {p.id: p for p in persons.values()}
    for p in persons.values():
        source = p.ref_id if p.kind == "section" else reference_votes[p.id].most_common(1)[0][0]
        p.reference = grid(source)
        p.daily_target = -(-p.weekly_periods // (len(p.reference) or 1))
    shim = SimpleNamespace(rules=rules, persons=by_id)
    penalty = 0
    for (person_id, day), items in days.items():
        terms = day_terms(shim, person_id, day, list(items.values()))
        penalty += weigh_soft(shim, terms)
        counts.update({k: v for k, v in terms.items() if k in SOFT_NAMES})
    penalty += counts["seat_waste"] * rules.weight_seat_waste
    penalty += counts["late_sessions"] * rules.weight_late_session
    penalty += counts["outside_preference"] * rules.weight_preference
    return {
        "hard_violations": 0,
        "soft_penalty": penalty,
        "soft": [{"key": k, "label": label, "count": counts[k]} for k, label in SOFT_NAMES.items()],
        "seat_use_percent": round(100 * students / seats, 1) if seats else None,
        "rooms_used": len({r["room_id"] for r in rows}),
        "rooms_available": sum(1 for r in rooms_map.values() if r.is_active),
    }


__all__ = ["physical_classes", "score_rows", "sessions_of"]
