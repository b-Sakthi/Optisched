"""The single definition of every constraint, used by all algorithms.

GA, SA, the greedy baseline and the hybrid are all scored by this file, and the CP-SAT
model in cpsat.py encodes exactly the same rules (tests/test_scheduling_engine.py checks
that the two agree). That is what makes the algorithm comparison fair.

The cost of a timetable is the sum of three independent kinds of terms:

    person-day terms   everything that depends on one person's sessions on one day
    room terms         more sessions than rooms of a class at the same moment
    session terms      preferences, late sessions and wasted seats

Because the terms are independent, moving one session only changes a few of them. `State`
uses that to evaluate a move in microseconds instead of re-scoring the whole timetable.
"""

from __future__ import annotations

from collections import defaultdict

from app.scheduling.problem import Assignment, Problem

HARD_WEIGHT = 10_000  # one hard violation always outweighs any soft improvement

HARD_NAMES = {
    "overlap": "Person double-booked",
    "travel": "Not enough time to travel between campuses",
    "span": "Day longer than the allowed span",
    "continuous": "Too many hours of teaching without a rest",
    "daily_load": "More periods in a day than allowed",
    "room": "Room double-booked",
    "unscheduled": "Session not scheduled",
}
SOFT_NAMES = {
    "student_gaps": "Idle periods for students",
    "faculty_gaps": "Idle periods for faculty",
    "section_balance": "Uneven days for students",
    "faculty_balance": "Uneven days for faculty",
    "subject_repeats": "Same subject twice in a day",
    "campus_switches": "Campus changes within a day",
    "outside_preference": "Sessions outside preferred hours",
    "late_sessions": "Late sessions",
    "seat_waste": "Oversized rooms",
}

# One item on a person's day: (start, end, campuses, tag, periods)
# `campuses` is a tuple because a section in an elective basket may be split across rooms.
# If those rooms are on different campuses, some students would have to travel to reach any
# neighbouring class, so such a session needs the travel gap on both sides.


def day_terms(problem: Problem, person_id: int, day: int, items: list[tuple]) -> dict[str, int]:
    """Raw counts of every person-day constraint for one person on one day."""
    rules = problem.rules
    person = problem.persons[person_id]
    is_faculty = person.kind == "faculty"
    terms: dict[str, int] = {}
    if not items:
        return terms
    items = sorted(items)
    n = len(items)

    overlap = travel = 0
    for i in range(n):
        end_i, campus_i = items[i][1], items[i][2]
        for j in range(i + 1, n):
            start_j = items[j][0]
            if start_j < end_i:
                overlap += 1
            elif rules.campus_travel_minutes and start_j - end_i < rules.campus_travel_minutes:
                if len({*campus_i, *items[j][2]}) > 1:
                    travel += 1
            else:
                break
    if overlap:
        terms["overlap"] = overlap
    if travel:
        terms["travel"] = travel

    first, last = items[0][0], max(item[1] for item in items)
    if rules.max_day_span_minutes and last - first > rules.max_day_span_minutes:
        terms["span"] = 1

    n_periods = sum(len(item[4]) for item in items)
    if is_faculty:
        if rules.max_continuous_minutes:
            taught, previous_end, broken = 0, None, 0
            for start, end in sorted(p for item in items for p in item[4]):
                if previous_end is None or start - previous_end >= rules.min_rest_minutes:
                    taught = 0
                before, taught = taught, taught + end - start
                if taught > rules.max_continuous_minutes >= before:
                    broken += 1
                previous_end = end
            if broken:
                terms["continuous"] = broken
        if person.max_periods_per_day and n_periods > person.max_periods_per_day:
            terms["daily_load"] = n_periods - person.max_periods_per_day

    if n > 1:
        idle = 0
        for p_start, p_end in person.reference.get(day, ()):
            if p_start < first or p_end > last:
                continue
            for item in items:
                if item[0] < p_end and item[1] > p_start:
                    break
            else:
                idle += 1
        if idle:
            terms["faculty_gaps" if is_faculty else "student_gaps"] = idle

        if not is_faculty:
            tags = [item[3] for item in items if item[3] >= 0]
            repeats = len(tags) - len(set(tags))
            if repeats:
                terms["subject_repeats"] = repeats

    campuses = {c for item in items for c in item[2]}
    if len(campuses) > 1:
        terms["campus_switches"] = len(campuses) - 1

    if n_periods > person.daily_target:
        terms["faculty_balance" if is_faculty else "section_balance"] = (
            n_periods - person.daily_target
        )
    return terms


_HARD_DAY = ("overlap", "travel", "span", "continuous", "daily_load")


def weigh_soft(problem: Problem, terms: dict[str, int]) -> int:
    r = problem.rules
    weights = {
        "student_gaps": r.weight_student_gap,
        "faculty_gaps": r.weight_faculty_gap,
        "section_balance": r.weight_section_balance,
        "faculty_balance": r.weight_faculty_balance,
        "subject_repeats": r.weight_subject_repeat,
        "campus_switches": r.weight_campus_switch,
    }
    return sum(weights[name] * n for name, n in terms.items() if name in weights)


def fixed_items(problem: Problem, person_id: int, day: int) -> list[tuple]:
    return [
        (f.start, f.end, (f.campus,), -1, ((f.start, f.end),))
        for f in problem.persons[person_id].fixed
        if f.day == day
    ]


class State:
    """A timetable that supports fast incremental moves.

    Everything a (group, time, rooms) choice touches is worked out once and kept as a
    "plan"; a day's cost is remembered per set of sessions. A move is then a few list and
    dictionary operations, which gives tens of thousands of evaluated moves per second.
    """

    def __init__(self, problem: Problem, assignment: list[Assignment | None] | None = None):
        self.p = problem
        n = len(problem.events)
        self.assignment: list[Assignment | None] = [None] * n
        self.group_of = [problem.groups[e.group] for e in problem.events]
        self.events_of: dict[int, list[int]] = defaultdict(list)
        for event, group in enumerate(self.group_of):
            for person in group.persons:
                self.events_of[person].append(event)

        # person-days are numbered person * 7 + day
        keys = len(problem.persons) * 7
        self.day_codes: list[list[int]] = [[] for _ in range(keys)]
        self.day_cost: list[tuple[int, int]] = [(0, 0)] * keys
        self._memo: list[dict] = [{} for _ in range(keys)]
        self._codes: dict[tuple, int] = {}
        self._items: list[tuple] = []
        self._plans: dict[tuple, tuple] = {}

        self.capacity = [len(rc.room_ids) for rc in problem.room_classes]
        self.room_load = [[0] * problem.n_atoms for _ in problem.room_classes]
        for class_id, loads in problem.room_base_load.items():
            for atom, load in loads.items():
                self.room_load[class_id][atom] = load
        self.hard, self.soft = n, 0
        for person in problem.persons:
            for day in {f.day for f in person.fixed}:
                key = person.id * 7 + day
                self.day_codes[key] = [
                    self._code(item) for item in fixed_items(problem, person.id, day)
                ]
                self._refresh(key)
        if assignment:
            for event, value in enumerate(assignment):
                if value is not None:
                    self.place(event, value)

    # -- bookkeeping --------------------------------------------------------------------
    def _code(self, item: tuple) -> int:
        code = self._codes.get(item)
        if code is None:
            code = self._codes[item] = len(self._items)
            self._items.append(item)
        return code

    def _plan(self, group, value: Assignment) -> tuple:
        """(soft cost, [(room load list, capacity)...], atoms, [(person-day, item code)...])"""
        placement_id, classes = value
        placement = self.p.placements[placement_id]
        soft = group.linear_cost.get(placement_id, 0)
        waste = self.p.rules.weight_seat_waste
        for part, class_id in zip(group.parts, classes):
            soft += waste * self.p.seat_waste(part, class_id)
        days = []
        for person in group.persons:
            campuses = tuple(sorted({
                self.p.room_classes[classes[i]].campus for i in group.parts_of[person]
            }))
            item = (placement.start, placement.end, campuses, group.tag, placement.periods)
            days.append((person * 7 + placement.day, self._code(item)))
        rooms = [(self.room_load[c], self.capacity[c]) for c in classes]
        plan = (soft, rooms, placement.atoms, days)
        self._plans[(group.id, value)] = plan
        return plan

    def _refresh(self, key: int) -> None:
        codes = tuple(sorted(self.day_codes[key]))
        new = self._memo[key].get(codes)
        if new is None:
            terms = day_terms(self.p, key // 7, key % 7, [self._items[c] for c in codes])
            new = (sum(terms.get(h, 0) for h in _HARD_DAY), weigh_soft(self.p, terms))
            if len(self._memo[key]) > 20_000:
                self._memo[key].clear()
            self._memo[key][codes] = new
        old = self.day_cost[key]
        if new is not old:
            self.hard += new[0] - old[0]
            self.soft += new[1] - old[1]
            self.day_cost[key] = new

    # -- moves --------------------------------------------------------------------------
    def place(self, event: int, value: Assignment) -> None:
        group = self.group_of[event]
        plan = self._plans.get((group.id, value)) or self._plan(group, value)
        self.assignment[event] = value
        self.hard -= 1
        self.soft += plan[0]
        for load, capacity in plan[1]:
            for atom in plan[2]:
                if load[atom] >= capacity:
                    self.hard += 1
                load[atom] += 1
        for key, code in plan[3]:
            self.day_codes[key].append(code)
            self._refresh(key)

    def remove(self, event: int) -> Assignment:
        value = self.assignment[event]
        plan = self._plans[(self.group_of[event].id, value)]
        self.assignment[event] = None
        self.hard += 1
        self.soft -= plan[0]
        for load, capacity in plan[1]:
            for atom in plan[2]:
                load[atom] -= 1
                if load[atom] >= capacity:
                    self.hard -= 1
        for key, code in plan[3]:
            self.day_codes[key].remove(code)
            self._refresh(key)
        return value

    @property
    def total(self) -> int:
        return self.hard * HARD_WEIGHT + self.soft

    # -- helpers used by the algorithms -------------------------------------------------
    def events_on(self, person: int, day: int) -> list[int]:
        return [
            e for e in self.events_of[person]
            if self.assignment[e] is not None
            and self.p.placements[self.assignment[e][0]].day == day
        ]

    def best_classes(self, event: int, placement_id: int) -> tuple[int, ...]:
        """Cheapest room class per part at this time, preferring classes with a free room."""
        group = self.group_of[event]
        atoms = self.p.placements[placement_id].atoms
        taken: dict[int, int] = {}
        chosen = []
        for part, ranked in zip(group.parts, self._ranked(group)):
            best, best_over = ranked[0], None
            for class_id in ranked:  # cheapest first, so the first free one is the best
                load = self.room_load[class_id]
                room = self.capacity[class_id] - taken.get(class_id, 0)
                over = 0
                for atom in atoms:
                    if load[atom] >= room:
                        over += 1
                if not over:
                    best = class_id
                    break
                if best_over is None or over < best_over:
                    best, best_over = class_id, over
            taken[best] = taken.get(best, 0) + 1
            chosen.append(best)
        return tuple(chosen)

    def _ranked(self, group) -> list[tuple[int, ...]]:
        ranked = self._plans.get(group.id)
        if ranked is None:
            ranked = [
                tuple(sorted(part.room_classes, key=lambda c: (self.p.seat_waste(part, c), c)))
                for part in group.parts
            ]
            self._plans[group.id] = ranked
        return ranked

    def conflicted_events(self) -> set[int]:
        """Events that take part in at least one hard violation."""
        found = {e for e, value in enumerate(self.assignment) if value is None}
        for key, (hard, _) in enumerate(self.day_cost):
            if hard:
                found.update(self.events_on(key // 7, key % 7))
        over = {
            (class_id, atom)
            for class_id, load in enumerate(self.room_load)
            for atom, n in enumerate(load)
            if n > self.capacity[class_id]
        }
        if over:
            for event, value in enumerate(self.assignment):
                if value is None:
                    continue
                atoms = self.p.placements[value[0]].atoms
                if any((c, a) in over for c in value[1] for a in atoms):
                    found.add(event)
        return found


def evaluate(problem: Problem, assignment: list[Assignment | None]) -> dict:
    """Full, non-incremental scoring of a timetable with a breakdown per constraint."""
    counts: dict[str, int] = defaultdict(int)
    days: dict[tuple[int, int], list[tuple]] = defaultdict(list)
    for person in problem.persons:
        for f in person.fixed:
            days[(person.id, f.day)].append(
                (f.start, f.end, (f.campus,), -1, ((f.start, f.end),))
            )
    room_load: dict[tuple[int, int], int] = defaultdict(int)
    for class_id, loads in problem.room_base_load.items():
        for atom, load in loads.items():
            room_load[(class_id, atom)] = load

    for event, value in zip(problem.events, assignment):
        if value is None:
            counts["unscheduled"] += 1
            continue
        group = problem.groups[event.group]
        placement = problem.placements[value[0]]
        for person in group.persons:
            campuses = tuple(sorted({
                problem.room_classes[value[1][i]].campus for i in group.parts_of[person]
            }))
            days[(person, placement.day)].append(
                (placement.start, placement.end, campuses, group.tag, placement.periods)
            )
        for part, class_id in zip(group.parts, value[1]):
            counts["seat_waste"] += problem.seat_waste(part, class_id)
            for atom in placement.atoms:
                if room_load[(class_id, atom)] >= len(problem.room_classes[class_id].room_ids):
                    counts["room"] += 1
                room_load[(class_id, atom)] += 1
        if placement.end > problem.rules.late_after:
            counts["late_sessions"] += 1
        counts["outside_preference"] += sum(
            problem.outside_preference(f, placement) for f in group.faculty
        )

    soft = 0
    for (person, day), items in days.items():
        terms = day_terms(problem, person, day, items)
        soft += weigh_soft(problem, terms)
        for name, n in terms.items():
            counts[name] += n
    r = problem.rules
    soft += counts["seat_waste"] * r.weight_seat_waste
    soft += counts["late_sessions"] * r.weight_late_session
    soft += counts["outside_preference"] * r.weight_preference
    hard = {name: counts.get(name, 0) for name in HARD_NAMES}
    return {
        "hard_violations": sum(hard.values()),
        "soft_penalty": soft,
        "hard": hard,
        "soft": {name: counts.get(name, 0) for name in SOFT_NAMES},
    }
