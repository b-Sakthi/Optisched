"""Manual changes to a generated timetable, checked before they are applied.

Moving a class moves everything that has to stay with it: all periods of a lab block, all
sections of a joint class, and all parallel electives of a basket.
"""

from __future__ import annotations

from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import ClassSection, FacultyAvailability
from app.scheduling.problem import DAYS
from app.schemas.timetable import TimetableGenerateRequest
from app.services.grid import to_clock, to_minutes
from app.services.metrics import score_rows
from app.services.problem_builder import THEORY_ROOMS, _grids
from app.services.published import chronological, effective_entries, entry_to_dict
from app.services.timetable_service import check_schedule, validation_context
from app.services.validator import validate_schedule


class Editor:
    def __init__(self, db: Session, rows: list[dict]):
        self.db, self.rows = db, rows
        self.context = validation_context(db)
        ids = {r["class_id"] for r in rows}
        sections = db.query(ClassSection).filter(ClassSection.id.in_(ids)).all()
        if len(sections) != len(ids):
            raise HTTPException(400, detail="The timetable contains a section that no longer exists.")
        self.grids = _grids(db, sections, TimetableGenerateRequest(scope="university"))[0]
        self.external = [entry_to_dict(e) for e in effective_entries(db, exclude_sections=ids)]
        self.offering = {(o.class_id, o.subject_id): o for o in self.context["offerings"]}

    # -- what moves together ------------------------------------------------------------
    def moving_rows(self, session_key: str) -> list[dict]:
        chosen = [r for r in self.rows if r.get("session_key") == session_key]
        if not chosen:
            raise HTTPException(404, detail="This class is no longer in the timetable. Reload and try again.")
        first = chosen[0]
        times = {(r["day"], r["start_time"]) for r in chosen}
        joint, basket = first.get("combined_group"), first.get("elective_basket")
        if not joint and not basket:
            return chosen
        baskets = {basket} if basket else set()
        return [
            r for r in self.rows
            if (r["day"], r["start_time"]) in times
            and (r.get("session_key") == session_key
                 or (joint and r.get("combined_group") == joint)
                 or r.get("elective_basket") in baskets and r.get("elective_basket"))
        ]

    def headcount(self, rows: list[dict]) -> int:
        total = 0
        for class_id, subject_id in {(r["class_id"], r["subject_id"]) for r in rows}:
            offering = self.offering.get((class_id, subject_id))
            section = self.context["sections_map"][class_id]
            total += (offering and offering.expected_students) or section.student_count or 0
        return total

    def suitable_rooms(self, rows: list[dict]) -> list:
        offering = self.offering.get((rows[0]["class_id"], rows[0]["subject_id"]))
        lab = offering.requires_lab if offering else rows[0]["room_type"] == "lab"
        need = self.headcount(rows)
        rooms = [
            r for r in self.context["rooms_map"].values()
            if r.is_active and r.capacity >= need
            and (r.room_type == "lab" if lab else r.room_type in THEORY_ROOMS)
        ]
        homes = {self.context["sections_map"][r["class_id"]].campus for r in rows} - {None}
        if self.context["rules"].keep_sections_on_home_campus and any(r.campus in homes for r in rooms):
            rooms = [r for r in rooms if r.campus in homes]
        return sorted(rooms, key=lambda r: (r.capacity, r.name))

    def _blocks(self, class_id: int, length: int) -> set[tuple]:
        by_day = defaultdict(list)
        for slot in self.grids[class_id]:
            by_day[slot["day"]].append((slot["start_minute"], slot["end_minute"]))
        gap = self.context["rules"].max_block_gap_minutes
        found = set()
        for day, periods in by_day.items():
            periods.sort()
            for i in range(len(periods) - length + 1):
                block = periods[i:i + length]
                if all(b[0] - a[1] <= gap for a, b in zip(block, block[1:])):
                    found.add((day, tuple(block)))
        return found

    # -- options ------------------------------------------------------------------------
    def options(self, session_key: str) -> dict:
        moving = self.moving_rows(session_key)
        moving_ids = {id(r) for r in moving}
        rest = [r for r in self.rows if id(r) not in moving_ids]
        length = len({r["start_time"] for r in moving})
        class_ids = {r["class_id"] for r in moving}
        times = set.intersection(*(self._blocks(c, length) for c in class_ids))
        people = {r["faculty_id"] for r in moving}
        # one group per room needed at the same time (parallel electives need several)
        lanes: dict[tuple, list[dict]] = defaultdict(list)
        for r in moving:
            lanes[(r["faculty_id"], r["room_id"])].append(r)
        rooms = {key: self.suitable_rooms(rows) for key, rows in lanes.items()}

        everyone = [*rest, *self.external]
        related = [r for r in rest if r["class_id"] in class_ids or r["faculty_id"] in people]
        related_external = [r for r in self.external if r["faculty_id"] in people]
        current = (moving[0]["day"], min(r["start_time"] for r in moving))
        result = []
        for day, block in sorted(times, key=lambda t: (DAYS.index(t[0]), t[1])):
            start, end = block[0][0], block[-1][1]
            busy_rooms = {
                r["room_id"]: r for r in everyone
                if r["day"] == day and to_minutes(r["start_time"]) < end and to_minutes(r["end_time"]) > start
            }
            chosen, reasons, taken = {}, [], set()
            for (faculty_id, room_id), candidates in rooms.items():
                free = [r for r in candidates if r.id not in busy_rooms and r.id not in taken]
                keep = next((r for r in free if r.id == room_id), None)
                pick = keep or (free[0] if free else None)
                if pick is None:
                    reasons.append("No suitable room is free")
                    continue
                taken.add(pick.id)
                chosen[(faculty_id, room_id)] = pick
            is_current = (day, to_clock(start)) == current
            if not is_current:
                reasons = self._busy(day, start, end, class_ids, people, rest) or reasons
            moved = self._rebuild(lanes, chosen, day, block) if not reasons else []
            if moved and not is_current:
                report = validate_schedule(
                    [*related, *moved], external_rows=related_external, **self.context
                )
                touched_before = self._baseline(related, moving, related_external)
                for items in report["details"].values():
                    reasons.extend(m for m in items if m not in touched_before)
            result.append({
                "day": day,
                "start_time": to_clock(start),
                "end_time": to_clock(end),
                "is_current": is_current,
                "allowed": not reasons,
                "reasons": self._short(reasons),
                "rooms": [r.name for r in chosen.values()],
            })
        first = moving[0]
        room_choices = []
        if len(lanes) == 1:
            (only,) = rooms.values()
            starts = [to_minutes(r["start_time"]) for r in moving]
            ends = [to_minutes(r["end_time"]) for r in moving]
            busy = {
                r["room_id"] for r in everyone
                if r["day"] == first["day"] and to_minutes(r["start_time"]) < max(ends)
                and to_minutes(r["end_time"]) > min(starts)
            }
            room_choices = [
                {"id": r.id, "name": r.name, "capacity": r.capacity, "campus": r.campus,
                 "is_current": r.id == first["room_id"]}
                for r in only if r.id not in busy
            ]
        return {
            "session_key": session_key,
            "subject_code": first["subject_code"],
            "subject_name": first["subject_name"],
            "sections": sorted({r["class_name"] for r in moving}),
            "faculty": sorted({r["faculty_name"] for r in moving}),
            "periods": length,
            "grid": [
                {"start_time": to_clock(s), "end_time": to_clock(e)}
                for s, e in sorted({
                    (slot["start_minute"], slot["end_minute"]) for c in class_ids for slot in self.grids[c]
                })
            ],
            "options": result,
            "rooms": room_choices,
        }

    def _busy(self, day, start, end, class_ids, people, rest) -> list[str]:
        """The plainest reason first: someone already has a class then."""
        found = []
        for r in [*rest, *self.external]:
            if r["day"] != day or to_minutes(r["start_time"]) >= end or to_minutes(r["end_time"]) <= start:
                continue
            if r["class_id"] in class_ids:
                found.append(f"{r['class_name']} has {r['subject_code']}")
            if r["faculty_id"] in people:
                found.append(f"{r['faculty_name']} teaches {r['class_name']}")
        return found

    def _baseline(self, related, moving, external) -> set[str]:
        """Problems that exist already are not blamed on the move."""
        if not hasattr(self, "_known"):
            report = validate_schedule([*related, *moving], external_rows=external, **self.context)
            self._known = {m for items in report["details"].values() for m in items}
        return self._known

    @staticmethod
    def _short(reasons: list[str]) -> list[str]:
        unique = list(dict.fromkeys(reasons))
        return unique[:4]

    @staticmethod
    def _rebuild(lanes, chosen, day, block) -> list[dict]:
        rows = []
        for key, lane in lanes.items():
            room = chosen[key]
            by_course = defaultdict(list)
            for r in lane:
                by_course[(r["class_id"], r["subject_id"])].append(r)
            for course_rows in by_course.values():
                course_rows.sort(key=lambda r: to_minutes(r["start_time"]))
                for r, (start, end) in zip(course_rows, block):
                    rows.append({
                        **r, "day": day, "start_time": to_clock(start), "end_time": to_clock(end),
                        "room_id": room.id, "room_name": room.name, "room_type": room.room_type,
                        "campus": room.campus, "building": room.building,
                    })
        return rows

    # -- applying -----------------------------------------------------------------------
    def move(self, session_key: str, day: str, start_time: str, room_id: int | None) -> list[dict]:
        moving = self.moving_rows(session_key)
        moving_ids = {id(r) for r in moving}
        length = len({r["start_time"] for r in moving})
        start = to_minutes(start_time)
        block = next(
            (b for d, b in set.intersection(*(
                self._blocks(c, length) for c in {r["class_id"] for r in moving}))
             if d == day and b[0][0] == start), None)
        if block is None:
            raise HTTPException(400, detail=f"{day} {start_time} is not a period for these sections.")
        lanes: dict[tuple, list[dict]] = defaultdict(list)
        for r in moving:
            lanes[(r["faculty_id"], r["room_id"])].append(r)
        rest = [r for r in self.rows if id(r) not in moving_ids]
        busy = {
            r["room_id"] for r in [*rest, *self.external]
            if r["day"] == day and to_minutes(r["start_time"]) < block[-1][1]
            and to_minutes(r["end_time"]) > block[0][0]
        }
        chosen, taken = {}, set()
        for key, lane in lanes.items():
            candidates = self.suitable_rooms(lane)
            if room_id is not None and len(lanes) == 1:
                candidates = [r for r in candidates if r.id == room_id]
            free = [r for r in candidates if r.id not in busy and r.id not in taken]
            pick = next((r for r in free if r.id == key[1]), None) or (free[0] if free else None)
            if pick is None:
                raise HTTPException(409, detail="No suitable room is free at that time.")
            taken.add(pick.id)
            chosen[key] = pick
        moved = self._rebuild(lanes, chosen, day, block)
        names = {
            (c, s["day"], s["start_minute"]): s["name"] for c, grid in self.grids.items() for s in grid
        }
        new_key = f"{day}-{to_minutes(start_time)}"
        for r in moved:
            r["period"] = names[(r["class_id"], r["day"], to_minutes(r["start_time"]))]
            offering = self.offering.get((r["class_id"], r["subject_id"]))
            r["session_key"] = f"{offering.id if offering else r['subject_id']}-{new_key}"
        return chronological([*rest, *moved])

    def score(self, rows: list[dict]) -> dict:
        preferred = defaultdict(list)
        for a in self.db.query(FacultyAvailability).filter(FacultyAvailability.is_available.is_(True)):
            preferred[a.faculty_id].append(
                (DAYS.index(a.day), to_minutes(a.start_time), to_minutes(a.end_time)))
        lanes = defaultdict(list)
        for r in rows:
            lanes[(r["faculty_id"], DAYS.index(r["day"]), to_minutes(r["start_time"]))].append(r)
        return score_rows(
            rows, self.context["rules"], self.grids, preferred, self.context["rooms_map"],
            {key: self.headcount(lane) for key, lane in lanes.items()},
        )

    def report(self, rows: list[dict]) -> dict:
        return check_schedule(self.db, rows, self.context)
