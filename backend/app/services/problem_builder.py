"""Turns database records into a scheduling `Problem`, and a `Solution` back into rows.

Every situation that makes a timetable impossible for an obvious reason is reported here,
before the solver runs, in words an administrator can act on.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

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
    TimetableConfig,
)
from app.scheduling.problem import (
    DAYS,
    Event,
    FixedSession,
    Group,
    Part,
    Person,
    Placement,
    Problem,
    RoomClass,
    Rules,
    Solution,
)
from app.schemas.timetable import DaySchedule, TimetableGenerateRequest
from app.services.grid import DEFAULT_DAYS, flatten_and_validate_days, to_minutes
from app.services.published import effective_entries, entry_to_dict
from app.services.rules import load_rules

THEORY_ROOMS = {"classroom", "lecture_hall"}
MAIN_CAMPUS = "Main Campus"


def fail(message: str, status: int = 400):
    raise HTTPException(status_code=status, detail=message)


@dataclass
class Built:
    """A problem plus everything needed to describe its solution to people."""

    problem: Problem
    rules: Rules
    sections: list[ClassSection]
    offerings: list[CourseOffering]
    section_map: dict[int, ClassSection]
    faculty_map: dict[int, Faculty]
    subject_map: dict[int, Subject]
    rooms: list[Room]
    qualified: dict[int, set[int]]
    blocked: dict[int, list[tuple[str, int, int]]]
    external_rows: list[dict]
    section_slots: dict[int, list[dict]]
    configured_semesters: list[int]
    default_semesters: list[int]
    working_hours: str
    configuration_status: str
    offering_map: dict[int, CourseOffering] = field(default_factory=dict)
    combined_key: dict[int, str | None] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    required_periods: int = 0
    pinned_rows: list[dict] = field(default_factory=list)  # joint sessions already published


# ---------------------------------------------------------------------- sections and grids
def select_sections(db: Session, request: TimetableGenerateRequest) -> list[ClassSection]:
    if request.scope in {"class", "section"} and request.class_id is None:
        fail("class_id is required for class/section scope.")
    if request.scope in {"semester", "department"} and not request.department:
        fail(f"department is required for {request.scope} scope.")
    if request.scope == "semester" and request.semester is None:
        fail("semester is required for semester scope.")

    query = db.query(ClassSection).filter(ClassSection.is_active.is_(True))
    if request.scope in {"class", "section"}:
        query = query.filter(ClassSection.id == request.class_id)
    elif request.scope == "semester":
        query = query.filter(
            ClassSection.department == request.department,
            ClassSection.semester == request.semester,
        )
    elif request.scope == "department":
        query = query.filter(ClassSection.department == request.department)
    sections = query.order_by(ClassSection.semester, ClassSection.name).all()
    if not sections:
        fail("No active class sections matched this scope.", 404)
    return sections


def _grids(db: Session, sections, request):
    """Weekly periods for each section: request override, saved timing grid, or default."""
    saved: dict = {}
    if request.days is None:
        for config in db.query(TimetableConfig).filter(TimetableConfig.is_active.is_(True)):
            key = (config.department, config.semester) if config.department else config.semester
            saved[key] = config
    slots, configured, default, windows = {}, set(), set(), []
    cache: dict = {}
    for section in sections:
        config = saved.get((section.department, section.semester)) or saved.get(section.semester)
        key = config.id if config else "default"
        if key not in cache:
            if request.days is not None:
                days = request.days
            elif config:
                days = [DaySchedule.model_validate(d) for d in config.days]
            else:
                days = DEFAULT_DAYS
            cache[key] = flatten_and_validate_days(days)
        slots[section.id] = cache[key]
        if config:
            configured.add(section.semester)
            windows.append((config.working_hours_start, config.working_hours_end))
        else:
            default.add(section.semester)
            windows.append((None, None))

    every = [s for grid in slots.values() for s in grid]
    earliest = min(s["start_time"] for s in every)
    latest = max(s["end_time"] for s in every)
    if request.days is not None:
        return slots, [], sorted(default), f"{earliest}-{latest}", "custom_request"
    if len(set(windows)) == 1 and windows[0][0]:
        display = f"{windows[0][0]}-{windows[0][1] or latest}"
    else:
        display = f"{earliest}-{latest}"
    status = "mixed" if configured and default else "saved" if configured else "fallback"
    return slots, sorted(configured), sorted(default - configured), display, status


# ---------------------------------------------------------------------- joint classes
def _expand_joint_partners(db, sections, offerings, published_rows, notes):
    """A joint class or elective basket has to be planned for all its sections together.

    If the partners already have a published timetable, their shared sessions stay where
    they are and the selected sections join them. Other partners are added to the scope.
    """
    ids = {s.id for s in sections}
    pinned: dict[str, list[dict]] = {}
    while True:
        keys = {("combined_group", o.combined_group) for o in offerings if o.combined_group}
        keys |= {("elective_basket", o.elective_basket) for o in offerings if o.elective_basket}
        missing: set[int] = set()
        for column, key in sorted(keys):
            partners = (
                db.query(CourseOffering)
                .join(ClassSection, ClassSection.id == CourseOffering.class_id)
                .filter(
                    getattr(CourseOffering, column) == key,
                    CourseOffering.class_id.notin_(ids),
                    ClassSection.is_active.is_(True),
                )
                .all()
            )
            if not partners:
                continue
            rows = [
                r for r in published_rows
                if r["class_id"] not in ids and r.get(column) == key
            ]
            if rows:
                pinned[key] = rows
            else:
                missing |= {p.class_id for p in partners}
        if not missing:
            break
        added = db.query(ClassSection).filter(ClassSection.id.in_(missing)).all()
        notes.append(
            "Added "
            + ", ".join(sorted(s.name for s in added))
            + " because they share joint classes or electives with the selected sections."
        )
        sections = sections + sorted(added, key=lambda s: (s.semester, s.name))
        ids |= missing
        offerings = (
            db.query(CourseOffering)
            .filter(CourseOffering.class_id.in_(ids))
            .order_by(CourseOffering.class_id, CourseOffering.subject_id)
            .all()
        )
    return sections, offerings, pinned


# ---------------------------------------------------------------------- main entry point
def build_problem(db: Session, request: TimetableGenerateRequest) -> Built:
    notes: list[str] = []
    rules = load_rules(db)
    sections = select_sections(db, request)
    offerings = (
        db.query(CourseOffering)
        .filter(CourseOffering.class_id.in_([s.id for s in sections]))
        .order_by(CourseOffering.class_id, CourseOffering.subject_id)
        .all()
    )
    published = (
        [entry_to_dict(e) for e in effective_entries(db)] if request.respect_published else []
    )
    sections, offerings, pinned = _expand_joint_partners(db, sections, offerings, published, notes)
    section_map = {s.id: s for s in sections}
    slots, configured, default, hours, config_status = _grids(db, sections, request)
    if not offerings:
        fail("No course offerings are configured for this scope.")

    faculty_map = {f.id: f for f in db.query(Faculty).filter(Faculty.is_active.is_(True))}
    subject_map = {s.id: s for s in db.query(Subject)}
    rooms = db.query(Room).filter(Room.is_active.is_(True)).order_by(Room.name).all()
    if not rooms:
        fail("Add at least one active room before generating.")
    qualified: dict[int, set[int]] = defaultdict(set)
    for row in db.query(FacultySubject):
        qualified[row.subject_id].add(row.faculty_id)

    for offering in offerings:
        section = section_map.get(offering.class_id)
        faculty = faculty_map.get(offering.faculty_id)
        subject = subject_map.get(offering.subject_id)
        if not section or not faculty or not subject:
            fail(
                f"Course offering {offering.id} references a missing/inactive section, "
                "faculty, or subject."
            )
        able = qualified.get(offering.subject_id)
        if able and offering.faculty_id not in able:
            names = sorted(faculty_map[i].name for i in able if i in faculty_map)
            fail(
                f"Faculty '{faculty.name}' is not qualified to teach subject "
                f"'{subject.code}: {subject.name}'. "
                f"Qualified faculty: {', '.join(names) if names else 'None registered'}."
            )

    external = [r for r in published if r["class_id"] not in section_map]

    blocked: dict[int, list[tuple[str, int, int]]] = defaultdict(list)
    preferred: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for a in db.query(FacultyAvailability):
        start, end = to_minutes(a.start_time), to_minutes(a.end_time)
        if a.is_available:
            preferred[a.faculty_id].append((DAYS.index(a.day), start, end))
        else:
            blocked[a.faculty_id].append((a.day.strip().lower(), start, end))

    built = Built(
        problem=None, rules=rules, sections=sections, offerings=offerings,
        section_map=section_map, faculty_map=faculty_map, subject_map=subject_map, rooms=rooms,
        qualified=dict(qualified), blocked=dict(blocked), external_rows=external,
        section_slots=slots, configured_semesters=configured, default_semesters=default,
        working_hours=hours, configuration_status=config_status,
        offering_map={o.id: o for o in offerings}, notes=notes,
        required_periods=sum(o.weekly_periods for o in offerings),
    )
    _Builder(built, preferred, pinned).run()
    return built


class _Builder:
    def __init__(self, built: Built, preferred, pinned):
        self.b = built
        self.preferred = preferred
        self.pinned = pinned
        self.campuses: list[str] = []
        self.persons: list[Person] = []
        self.person_of: dict[tuple[str, int], int] = {}
        self.placement_ids: dict[tuple, int] = {}
        self.placements: list[tuple] = []  # (day, periods)

    def campus(self, name: str | None) -> int:
        name = (name or "").strip() or MAIN_CAMPUS
        if name not in self.campuses:
            self.campuses.append(name)
        return self.campuses.index(name)

    def person(self, kind: str, ref) -> int:
        key = (kind, ref.id)
        if key not in self.person_of:
            limit = 0
            if kind == "faculty":
                limit = ref.max_periods_per_day or self.b.rules.default_faculty_periods_per_day
            person = Person(
                id=len(self.persons), kind=kind, ref_id=ref.id, name=ref.name,
                max_periods_per_day=limit or 0,
                preferred=self.preferred.get(ref.id, []) if kind == "faculty" else [],
            )
            self.persons.append(person)
            self.person_of[key] = person.id
        return self.person_of[key]

    # -- rooms --------------------------------------------------------------------------
    def make_room_classes(self) -> None:
        busy_rooms = {r["room_id"] for r in self.b.external_rows}
        groups: dict[tuple, list[Room]] = defaultdict(list)
        for room in self.b.rooms:
            key = (room.room_type, room.capacity, self.campus(room.campus))
            if room.id in busy_rooms:
                key += (room.id,)  # has bookings of its own, so it is not interchangeable
            groups[key].append(room)
        self.room_classes = [
            RoomClass(i, key[0], key[1], key[2], tuple(r.id for r in members))
            for i, (key, members) in enumerate(
                sorted(groups.items(), key=lambda kv: (kv[0][1], str(kv[0])))
            )
        ]
        self.class_of_room = {rid: rc.id for rc in self.room_classes for rid in rc.room_ids}

    def eligible_classes(self, needs_lab, headcount, sections, subject, joint) -> tuple[int, ...]:
        wanted = {"lab"} if needs_lab else THEORY_ROOMS
        right_type = [c for c in self.room_classes if c.room_type in wanted]
        if not right_type:
            fail(
                f"No active laboratory room is available for lab subject {subject.code}."
                if needs_lab
                else "No active classroom or lecture hall is available for non-lab subject "
                f"{subject.code}."
            )
        fits = [c for c in right_type if c.capacity >= headcount]
        if not fits:
            largest = max(c.capacity for c in right_type)
            kind = "laboratory room" if needs_lab else "classroom/lecture hall"
            short = "lab" if needs_lab else "classroom"
            who = (
                f"the joint class '{joint}' ({', '.join(s.name for s in sections)})"
                if len(sections) > 1 else f"section '{sections[0].name}'"
            )
            fail(
                f"No active {kind} has sufficient capacity for {who} "
                f"(requires {headcount} seats, maximum available {short} capacity is {largest})."
            )
        if self.b.rules.keep_sections_on_home_campus:
            homes = {self.campus(s.campus) for s in sections if s.campus}
            at_home = [c for c in fits if c.campus in homes]
            if at_home:
                fits = at_home
        return tuple(c.id for c in fits)

    # -- time ---------------------------------------------------------------------------
    def blocks(self, section_id: int, duration: int) -> set[tuple]:
        """All (day, periods) where this section can hold a session of `duration` periods."""
        by_day = defaultdict(list)
        for slot in self.b.section_slots[section_id]:
            by_day[DAYS.index(slot["day"])].append((slot["start_minute"], slot["end_minute"]))
        found = set()
        for day, periods in by_day.items():
            periods.sort()
            for i in range(len(periods) - duration + 1):
                block = periods[i:i + duration]
                if all(
                    b[0] - a[1] <= self.b.rules.max_block_gap_minutes
                    for a, b in zip(block, block[1:])
                ):
                    found.add((day, tuple(block)))
        return found

    def placement(self, key: tuple) -> int:
        if key not in self.placement_ids:
            self.placement_ids[key] = len(self.placements)
            self.placements.append(key)
        return self.placement_ids[key]

    # -- courses ------------------------------------------------------------------------
    def run(self) -> None:
        self._check_capacity()
        self.make_room_classes()
        for section in self.b.sections:
            self.person("section", section)

        # offerings -> joint classes -> baskets
        joint: dict[str, list[CourseOffering]] = defaultdict(list)
        for o in self.b.offerings:
            key = o.combined_group
            if not key and o.elective_basket:
                key = f"{o.elective_basket}/{self.b.faculty_map[o.faculty_id].employee_id}"
            joint[key or f"#{o.id}"].append(o)
        for key, members in joint.items():
            shared = key if len(members) > 1 or members[0].combined_group else None
            for o in members:
                self.b.combined_key[o.id] = shared
            self._check_joint(key, members)

        baskets: dict[str, list[tuple[str, list[CourseOffering]]]] = defaultdict(list)
        for key, members in joint.items():
            published = self.pinned.get(key) or self.pinned.get(members[0].elective_basket)
            if published:
                self._join_published(key, members, published)
                continue
            baskets[members[0].elective_basket or f"#{key}"].append((key, members))

        groups: list[Group] = []
        for basket_key, parts in baskets.items():
            groups.extend(self._groups_for(basket_key, parts))

        self._finish(groups)

    def _check_joint(self, key: str, members: list[CourseOffering]) -> None:
        first = members[0]
        for field_name, label in (
            ("faculty_id", "faculty member"), ("weekly_periods", "weekly periods"),
            ("requires_lab", "room type"), ("session_length", "session length"),
            ("elective_basket", "elective basket"),
        ):
            if len({getattr(o, field_name) for o in members}) > 1:
                fail(
                    f"The joint class '{key}' must have the same {label} for every section. "
                    "Correct the course requirements of its sections."
                )
        if len({o.class_id for o in members}) != len(members):
            fail(f"The joint class '{first.combined_group}' lists the same section twice.")

    def _session_length(self, o: CourseOffering) -> int:
        length = o.session_length
        if not length:
            length = self.b.rules.default_lab_block if o.requires_lab else 1
        return max(1, min(length, o.weekly_periods))

    def _groups_for(self, basket_key: str, joint_parts) -> list[Group]:
        b = self.b
        is_basket = not basket_key.startswith("#")
        first = joint_parts[0][1][0]
        weekly = {members[0].weekly_periods for _, members in joint_parts}
        lengths = {self._session_length(members[0]) for _, members in joint_parts}
        teachers = [members[0].faculty_id for _, members in joint_parts]
        if len(weekly) > 1 or len(lengths) > 1:
            fail(
                f"All electives in basket '{basket_key}' run at the same time, so they need the "
                "same weekly periods and session length."
            )
        if len(set(teachers)) != len(teachers):
            fail(f"Basket '{basket_key}' gives two parallel electives to the same faculty member.")

        parts, labels = [], []
        for key, members in joint_parts:
            subject = b.subject_map[members[0].subject_id]
            sections = [b.section_map[o.class_id] for o in members]
            headcount = sum(
                o.expected_students or b.section_map[o.class_id].student_count or 0 for o in members
            )
            parts.append(Part(
                faculty=self.person("faculty", b.faculty_map[members[0].faculty_id]),
                sections=tuple(self.person("section", s) for s in sections),
                headcount=headcount,
                room_classes=self.eligible_classes(
                    members[0].requires_lab, headcount, sections, subject, key
                ),
                offerings={self.person("section", b.section_map[o.class_id]): o.id for o in members},
            ))
            labels.append(subject.code)

        length = lengths.pop()
        periods = weekly.pop()
        shapes = [(length, periods // length)] if periods >= length else []
        if periods % length:
            shapes.append((periods % length, 1))

        section_ids = {o.class_id for _, members in joint_parts for o in members}
        groups = []
        for duration, count in shapes:
            times = set.intersection(*(self.blocks(s, duration) for s in section_ids))
            names = ", ".join(sorted(b.section_map[s].name for s in section_ids))
            if not times:
                if len(section_ids) > 1:
                    fail(
                        f"{'/'.join(labels)} is shared by {names}, but their timing grids have no "
                        "period in common. Give these sections the same period times."
                    )
                fail(
                    f"{'/'.join(labels)} for {names} needs {duration} consecutive periods, but the "
                    "timing grid has none. Shorten the session or change the grid."
                )
            groups.append(Group(
                id=0, label=f"{'/'.join(labels)} · {names}", parts=parts, duration=duration,
                count=count, placements=sorted(self.placement(t) for t in times),
                combined_key=None, basket_key=basket_key if is_basket else None, tag=first.id,
            ))
        return groups

    def _join_published(self, key: str, members: list[CourseOffering], published) -> None:
        """Attach the selected sections to joint sessions that are already published."""
        b = self.b
        sessions = {
            (r["day"], r["start_time"], r["end_time"], r["room_id"], r["faculty_id"]): r
            for r in published if r["combined_group"] == key
        }
        first = members[0]
        if len(sessions) != first.weekly_periods or any(
            r["faculty_id"] != first.faculty_id for r in sessions.values()
        ):
            fail(
                f"The joint class or elective '{key}' is already published for other sections "
                "with different details. Generate those sections together (semester, department "
                "or university scope).",
                409,
            )
        rooms = {r.id: r for r in b.rooms}
        for number, row in enumerate(published_order(sessions.values()), start=1):
            for o in members:
                section, subject = b.section_map[o.class_id], b.subject_map[o.subject_id]
                b.pinned_rows.append({
                    **{k: row[k] for k in (
                        "day", "period", "start_time", "end_time", "faculty_id", "faculty_name",
                        "room_id", "room_name", "room_type", "campus", "building",
                    )},
                    "class_id": section.id, "class_name": section.name,
                    "department": section.department, "semester": section.semester,
                    "subject_id": subject.id, "subject_code": subject.code,
                    "subject_name": subject.name, "occurrence": number,
                    "combined_group": key, "elective_basket": o.elective_basket,
                    "session_key": f"{o.id}-{row['day']}-{row['start_time']}",
                    "session_length": 1,
                })
                room = rooms.get(row["room_id"])
                fixed = FixedSession(
                    DAYS.index(row["day"]), to_minutes(row["start_time"]),
                    to_minutes(row["end_time"]), self.campus(room.campus if room else row["campus"]),
                )
                person = self.persons[self.person("section", section)]
                if fixed not in person.fixed:
                    person.fixed.append(fixed)

    # -- checks that need no solver -----------------------------------------------------
    def _check_capacity(self) -> None:
        b = self.b
        section_periods: Counter = Counter()
        basket_seen, joint_seen = set(), set()
        faculty_periods: Counter = Counter()
        theory = lab = 0
        for o in b.offerings:
            if not o.elective_basket or (o.class_id, o.elective_basket) not in basket_seen:
                section_periods[o.class_id] += o.weekly_periods
                basket_seen.add((o.class_id, o.elective_basket))
            key = o.combined_group or (o.elective_basket and f"{o.elective_basket}/{o.faculty_id}")
            if key and key in joint_seen:
                continue
            joint_seen.add(key)
            faculty_periods[o.faculty_id] += o.weekly_periods
            if o.requires_lab:
                lab += o.weekly_periods
            else:
                theory += o.weekly_periods

        for section_id, needed in section_periods.items():
            available = len(b.section_slots[section_id])
            if needed > available:
                section = b.section_map[section_id]
                fail(
                    f"Section {section.name} requires {needed} weekly periods, but its configured "
                    f"schedule only provides {available} periods. Add periods/days in Semester "
                    f"{section.semester} configuration or reduce course periods."
                )
        longest = max(len(grid) for grid in b.section_slots.values())
        elsewhere: Counter = Counter()
        seen = set()
        for r in b.external_rows:
            key = (r["faculty_id"], r["day"], r["start_time"])
            if key not in seen:
                seen.add(key)
                elsewhere[r["faculty_id"]] += 1
        overloaded = []
        for faculty_id, needed in faculty_periods.items():
            faculty = b.faculty_map[faculty_id]
            if needed > longest:
                fail(
                    f"Faculty member '{faculty.name}' is assigned {needed} weekly periods across "
                    "sections in this scope, which exceeds the maximum schedule capacity of "
                    f"{longest} periods. Add more faculty members to courses or distribute "
                    "teaching loads to avoid impossible overlaps."
                )
            total = needed + elsewhere[faculty_id]
            if faculty.max_periods_per_week and total > faculty.max_periods_per_week:
                overloaded.append(f"{faculty.name} ({total} of {faculty.max_periods_per_week})")
        if overloaded:
            fail(
                "These faculty would teach more periods a week than their limit: "
                f"{', '.join(sorted(overloaded))}. Reassign courses or raise the limits in Faculty."
            )
        n_theory = sum(r.room_type in THEORY_ROOMS for r in b.rooms)
        n_lab = sum(r.room_type == "lab" for r in b.rooms)
        if n_theory and theory > n_theory * longest:
            fail(
                f"Insufficient classroom capacity for this scope: requires {theory} theory "
                f"periods, but only {n_theory} active classroom(s) provide {n_theory * longest} "
                "total slots. Add more classroom/lecture hall rooms or reduce weekly lecture periods."
            )
        if n_lab and lab > n_lab * longest:
            fail(
                f"Insufficient laboratory capacity for this scope: requires {lab} lab periods, but "
                f"only {n_lab} active lab(s) provide {n_lab * longest} total slots. Add more "
                "laboratory rooms or reduce weekly lab periods."
            )

    # -- assembling ---------------------------------------------------------------------
    def _finish(self, groups: list[Group]) -> None:
        b = self.b
        external = b.external_rows
        cuts: dict[int, set[int]] = defaultdict(set)
        for day, periods in self.placements:
            cuts[day].update(t for period in periods for t in period)
        for person in self.persons:
            for f in person.fixed:
                cuts[f.day].update((f.start, f.end))
        for r in external:
            cuts[DAYS.index(r["day"])].update((to_minutes(r["start_time"]), to_minutes(r["end_time"])))
        atom_id, atoms_of_day = 0, {}
        for day in sorted(cuts):
            points = sorted(cuts[day])
            atoms_of_day[day] = [(s, e, atom_id + i) for i, (s, e) in enumerate(zip(points, points[1:]))]
            atom_id += len(points) - 1

        def atoms(day, start, end):
            return tuple(i for s, e, i in atoms_of_day[day] if s < end and e > start)

        placements = [
            Placement(i, day, periods[0][0], periods[-1][1], periods,
                      atoms(day, periods[0][0], periods[-1][1]))
            for i, (day, periods) in enumerate(self.placements)
        ]

        room_base: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        booked = set()
        for r in external:
            day, start, end = DAYS.index(r["day"]), to_minutes(r["start_time"]), to_minutes(r["end_time"])
            who = self.person_of.get(("faculty", r["faculty_id"]))
            class_id = self.class_of_room.get(r["room_id"])
            if (r["room_id"], day, start) not in booked:
                booked.add((r["room_id"], day, start))
                if class_id is not None:
                    for atom in atoms(day, start, end):
                        room_base[class_id][atom] += 1
                if who is not None:
                    campus = self.room_classes[class_id].campus if class_id is not None else 0
                    self.persons[who].fixed.append(FixedSession(day, start, end, campus))

        # times that can never work: faculty unavailable or already teaching elsewhere
        for index, group in enumerate(groups):
            group.id = index
            teachers = [self.persons[p.faculty] for p in group.parts]
            usable = []
            for pid in group.placements:
                pl = placements[pid]
                clash = any(
                    DAYS[pl.day].lower() == day and pl.start < end and pl.end > start
                    for t in teachers for day, start, end in b.blocked.get(t.ref_id, ())
                ) or any(
                    f.day == pl.day and pl.start < f.end and pl.end > f.start
                    for q in [*teachers, *(self.persons[i] for part in group.parts
                                           for i in part.sections)]
                    for f in q.fixed
                )
                if not clash:
                    usable.append(pid)
            if len(usable) < group.count:
                names = ", ".join(t.name for t in teachers)
                fail(
                    f"{group.label} needs {group.count} session(s) a week, but {names} is free for "
                    f"only {len(usable)} of the possible times. Check their unavailable hours and "
                    "published classes.",
                    409,
                )
            group.placements = usable

        self._reference_grids(groups)
        events = [
            Event(i, g) for i, g in enumerate(gr.id for gr in groups for _ in range(gr.count))
        ]
        b.problem = Problem(
            rules=b.rules, placements=placements, room_classes=self.room_classes,
            persons=self.persons, groups=groups, events=events, n_atoms=atom_id,
            campuses=self.campuses,
            room_base_load={c: dict(loads) for c, loads in room_base.items()},
        ).finalise()

    def _reference_grids(self, groups: list[Group]) -> None:
        """The periods used to count idle time. Faculty use the grid they teach in most."""
        grids = {}
        for section in self.b.sections:
            by_day = defaultdict(list)
            for slot in self.b.section_slots[section.id]:
                by_day[DAYS.index(slot["day"])].append((slot["start_minute"], slot["end_minute"]))
            grids[self.person_of[("section", section.id)]] = {d: sorted(p) for d, p in by_day.items()}
        votes: dict[int, Counter] = defaultdict(Counter)
        for group in groups:
            for part in group.parts:
                votes[part.faculty][part.sections[0]] += group.count * group.duration
        for person in self.persons:
            if person.id not in votes and person.kind == "faculty":
                continue
            if person.kind == "section":
                person.reference = grids[person.id]
            else:
                person.reference = grids[votes[person.id].most_common(1)[0][0]]


# ---------------------------------------------------------------------- solution -> rows
def solution_rows(built: Built, solution: Solution) -> list[dict]:
    p = built.problem
    room_by_id = {r.id: r for r in built.rooms}
    period_name = {
        (sid, DAYS.index(s["day"]), s["start_minute"]): s["name"]
        for sid, grid in built.section_slots.items() for s in grid
    }
    rooms = assign_rooms(p, solution)
    occurrence: Counter = Counter()
    rows = []
    in_time_order = sorted(
        (e for e in p.events if solution.assignment[e.id] is not None),
        key=lambda e: (p.placements[solution.assignment[e.id][0]].day,
                       p.placements[solution.assignment[e.id][0]].start, e.id),
    )
    for event in in_time_order:
        group = p.groups[event.group]
        placement = p.placements[solution.assignment[event.id][0]]
        for index, part in enumerate(group.parts):
            room = room_by_id[rooms[(event.id, index)]]
            faculty = built.faculty_map[p.persons[part.faculty].ref_id]
            for section_person in part.sections:
                offering = built.offering_map[part.offerings[section_person]]
                section = built.section_map[offering.class_id]
                subject = built.subject_map[offering.subject_id]
                for start, end in placement.periods:
                    occurrence[offering.id] += 1
                    rows.append({
                        "day": DAYS[placement.day],
                        "period": period_name[(section.id, placement.day, start)],
                        "start_time": f"{start // 60:02d}:{start % 60:02d}",
                        "end_time": f"{end // 60:02d}:{end % 60:02d}",
                        "class_id": section.id,
                        "class_name": section.name,
                        "department": section.department,
                        "semester": section.semester,
                        "subject_id": subject.id,
                        "subject_code": subject.code,
                        "subject_name": subject.name,
                        "faculty_id": faculty.id,
                        "faculty_name": faculty.name,
                        "room_id": room.id,
                        "room_name": room.name,
                        "room_type": room.room_type,
                        "occurrence": occurrence[offering.id],
                        "campus": room.campus,
                        "building": room.building,
                        "combined_group": built.combined_key.get(offering.id),
                        "elective_basket": offering.elective_basket,
                        "session_key": f"{offering.id}-{placement.day}-{placement.start}",
                        "session_length": group.duration,
                    })
    return rows + built.pinned_rows


def published_order(rows):
    return sorted(rows, key=lambda r: (DAYS.index(r["day"]), to_minutes(r["start_time"])))


def assign_rooms(p: Problem, solution: Solution) -> dict[tuple[int, int], int]:
    """Give every session a real room.

    The solver guarantees that a room class is never over-booked, so taking any free room in
    order of start time always works. Among the free rooms, the one the section used last is
    preferred, so students move as little as possible.
    """
    sessions = []
    for event in p.events:
        value = solution.assignment[event.id]
        if value is None:
            continue
        placement = p.placements[value[0]]
        for index, class_id in enumerate(value[1]):
            sessions.append((placement.day, placement.start, placement.end, event.id, index, class_id))
    busy_until: dict[tuple[int, int], int] = {}
    last_room: dict[tuple[int, int], int] = {}
    used: dict[int, Counter] = defaultdict(Counter)
    result = {}
    for day, start, end, event_id, index, class_id in sorted(sessions):
        room_ids = p.room_classes[class_id].room_ids
        free = [r for r in room_ids if busy_until.get((day, r), 0) <= start] or list(room_ids)
        lead = p.groups[p.events[event_id].group].parts[index].sections[0]
        room = min(
            free,
            key=lambda r: (r != last_room.get((day, lead)), -used[lead][r], room_ids.index(r)),
        )
        busy_until[(day, room)] = max(end, busy_until.get((day, room), 0))
        last_room[(day, lead)] = room
        used[lead][room] += 1
        result[(event_id, index)] = room
    return result
