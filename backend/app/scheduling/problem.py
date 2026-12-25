"""Data structures describing one timetabling problem.

Vocabulary
----------
Period      one teaching period in a section's weekly grid.
Placement   a time at which a session may run: one period, or several consecutive ones.
Group       a set of identical sessions, e.g. "DBMS for CSE-3A, 3 single periods a week".
            Identical sessions are interchangeable, which removes a lot of search symmetry.
Part        one teacher + one room inside a group. Ordinary classes have a single part.
            An elective basket has one part per elective, all taught at the same time.
Event       one session of a group that needs a placement and a room class per part.
RoomClass   rooms that are interchangeable for scheduling (same type, size and campus).
Person      anyone who cannot be in two places at once: a section or a faculty member.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@dataclass
class Rules:
    """Institution rules. Hard limits first, then soft-constraint weights."""

    # Hard limits (0 / None switches a rule off)
    max_day_span_minutes: int = 480  # 8 hours on campus inside the 08:00-18:00 window
    max_continuous_minutes: int = 180  # no more than 3 hours of teaching without a rest
    min_rest_minutes: int = 30  # a gap this long resets the continuous-teaching clock
    campus_travel_minutes: int = 30  # needed between sessions on different campuses
    max_block_gap_minutes: int = 20  # a lab block may span a short break but not lunch
    default_lab_block: int = 2  # labs run as 2 consecutive periods unless set per course
    default_faculty_periods_per_day: int = 0  # 0 = only use the limit set on the person
    keep_sections_on_home_campus: bool = True

    # Soft-constraint weights (0 = ignore)
    weight_student_gap: int = 10
    weight_faculty_gap: int = 3
    weight_section_balance: int = 5
    weight_faculty_balance: int = 3
    weight_subject_repeat: int = 8
    weight_campus_switch: int = 6
    weight_preference: int = 4
    weight_late_session: int = 3
    weight_seat_waste: int = 1
    late_after: int = 17 * 60  # sessions ending after this are "late"

    @classmethod
    def from_dict(cls, data: dict | None) -> "Rules":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (data or {}).items() if k in known and v is not None})

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Period:
    day: int
    index: int
    name: str
    start: int
    end: int


@dataclass(frozen=True)
class Placement:
    id: int
    day: int
    start: int
    end: int
    periods: tuple[tuple[int, int], ...]  # (start, end) of every period covered
    atoms: tuple[int, ...]  # elementary time slices covered, for overlap tests


@dataclass(frozen=True)
class RoomClass:
    id: int
    room_type: str
    capacity: int
    campus: int
    room_ids: tuple[int, ...]


@dataclass(frozen=True)
class FixedSession:
    """A session that is already decided, e.g. from another department's published timetable."""

    day: int
    start: int
    end: int
    campus: int


@dataclass
class Person:
    id: int
    kind: str  # "section" | "faculty"
    ref_id: int
    name: str
    max_periods_per_day: int = 0
    preferred: list[tuple[int, int, int]] = field(default_factory=list)  # (day, start, end)
    fixed: list[FixedSession] = field(default_factory=list)
    reference: dict[int, list[tuple[int, int]]] = field(default_factory=dict)  # day -> periods
    weekly_periods: int = 0
    daily_target: int = 0


@dataclass
class Part:
    faculty: int  # person id
    sections: tuple[int, ...]  # person ids
    headcount: int
    room_classes: tuple[int, ...]
    offerings: dict[int, int]  # section person id -> course offering id


@dataclass
class Group:
    id: int
    label: str
    parts: list[Part]
    duration: int  # periods per session
    count: int  # sessions per week
    placements: list[int]
    combined_key: str | None = None
    basket_key: str | None = None
    # derived
    sections: tuple[int, ...] = ()
    faculty: tuple[int, ...] = ()
    persons: tuple[int, ...] = ()
    tag: int = 0  # groups of the same course share a tag ("same subject twice a day")
    parts_of: dict[int, tuple[int, ...]] = field(default_factory=dict)  # person -> part idx
    linear_cost: dict[int, int] = field(default_factory=dict)  # placement -> soft cost


@dataclass(frozen=True)
class Event:
    id: int
    group: int


Assignment = tuple[int, tuple[int, ...]]  # (placement id, room class id per part)


@dataclass
class Solution:
    assignment: list[Assignment | None]
    status: str  # optimal | feasible | infeasible | unknown
    algorithm: str
    seconds: float
    iterations: int = 0
    history: list[tuple[float, int, int]] = field(default_factory=list)  # (sec, hard, soft)
    lower_bound: float | None = None


@dataclass
class Problem:
    rules: Rules
    placements: list[Placement]
    room_classes: list[RoomClass]
    persons: list[Person]
    groups: list[Group]
    events: list[Event]
    n_atoms: int
    campuses: list[str]
    room_base_load: dict[int, dict[int, int]] = field(default_factory=dict)  # class -> atom -> n

    def finalise(self) -> "Problem":
        """Fill in everything that can be derived from the inputs."""
        rules = self.rules
        for person in self.persons:
            person.weekly_periods = 0
        for group in self.groups:
            sections, faculty, parts_of = [], [], {}
            for index, part in enumerate(group.parts):
                faculty.append(part.faculty)
                parts_of.setdefault(part.faculty, []).append(index)
                for section in part.sections:
                    if section not in sections:
                        sections.append(section)
                    parts_of.setdefault(section, []).append(index)
            group.sections, group.faculty = tuple(sections), tuple(faculty)
            group.persons = tuple(sections + faculty)
            group.parts_of = {k: tuple(v) for k, v in parts_of.items()}
            for person_id in group.persons:
                self.persons[person_id].weekly_periods += group.count * group.duration
            group.linear_cost = {
                p: self._placement_cost(group, self.placements[p]) for p in group.placements
            }

        for person in self.persons:
            days = len(person.reference) or 1
            person.daily_target = -(-person.weekly_periods // days)
        return self

    def _placement_cost(self, group: Group, placement: Placement) -> int:
        rules, cost = self.rules, 0
        if rules.weight_late_session and placement.end > rules.late_after:
            cost += rules.weight_late_session
        if rules.weight_preference:
            for faculty_id in group.faculty:
                if self.outside_preference(faculty_id, placement):
                    cost += rules.weight_preference
        return cost

    def outside_preference(self, faculty_id: int, placement: Placement) -> bool:
        preferred = self.persons[faculty_id].preferred
        return bool(preferred) and not any(
            day == placement.day and start <= placement.start and placement.end <= end
            for day, start, end in preferred
        )

    def seat_waste(self, part: Part, class_id: int) -> int:
        """0 = well used, 3 = room is at least three-quarters empty."""
        if not part.headcount:
            return 0
        capacity = self.room_classes[class_id].capacity
        return max(0, min(3, int(4 * (capacity - part.headcount) / capacity)))
