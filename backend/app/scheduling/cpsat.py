"""Exact CP-SAT model.

Two ideas keep it much smaller than a "lesson x slot x room" model:

* identical weekly sessions of a course share variables (x[group, time] with a weekly
  count) instead of one set of variables per session, so the solver does not waste time
  on permutations of the same timetable;
* interchangeable rooms share variables (z[part, time, room class] with a capacity), and
  real room numbers are given out afterwards by rooms.py.

The model can be built for a subset of `free` events while every other session is held
fixed. The hybrid algorithm uses that to re-optimise one neighbourhood at a time.
"""

from __future__ import annotations

import os
import time
from collections import defaultdict

from ortools.sat.python import cp_model

from app.scheduling.evaluate import evaluate, fixed_items
from app.scheduling.problem import Assignment, Problem

WORKERS = min(8, os.cpu_count() or 1)
RULE_FAMILIES = ("travel", "span", "continuous", "daily_load")


class Model:
    def __init__(
        self,
        problem: Problem,
        assignment: list[Assignment | None] | None = None,
        free: set[int] | None = None,
        optimise: bool = True,
        skip_rules: frozenset[str] = frozenset(),
    ):
        self.p = problem
        self.m = cp_model.CpModel()
        self.optimise = optimise
        self.skip = skip_rules
        self.objective: list = []
        n = len(problem.events)
        self.assignment = assignment or [None] * n
        self.free = set(range(n)) if free is None else free
        self.free_by_group: dict[int, list[int]] = defaultdict(list)
        for event in sorted(self.free):
            self.free_by_group[problem.events[event].group].append(event)
        self.fixed_events = [
            e for e in range(n) if e not in self.free and self.assignment[e] is not None
        ]
        self.trivially_infeasible = False
        self._collect_fixed()
        self._variables()
        self._people()
        self._rooms()
        if optimise:
            self.m.Minimize(sum(self.objective) if self.objective else 0)

    # ------------------------------------------------------------------ fixed sessions
    def _collect_fixed(self) -> None:
        p = self.p
        self.touched = {
            person for g in self.free_by_group for person in p.groups[g].persons
        }
        # person -> day -> items (start, end, campuses, tag, periods)
        self.fixed: dict[tuple[int, int], list[tuple]] = defaultdict(list)
        for person in self.touched:
            for f in p.persons[person].fixed:
                self.fixed[(person, f.day)] = fixed_items(p, person, f.day)
        self.load: dict[tuple[int, int], int] = defaultdict(int)
        for class_id, loads in p.room_base_load.items():
            for atom, load in loads.items():
                self.load[(class_id, atom)] += load
        self.fixed_atoms: dict[int, set[int]] = defaultdict(set)
        for event in self.fixed_events:
            group = p.groups[p.events[event].group]
            placement_id, classes = self.assignment[event]
            placement = p.placements[placement_id]
            for class_id in classes:
                for atom in placement.atoms:
                    self.load[(class_id, atom)] += 1
            for person in group.persons:
                if person in self.touched:
                    campuses = tuple(sorted({
                        p.room_classes[classes[i]].campus for i in group.parts_of[person]
                    }))
                    self.fixed[(person, placement.day)].append(
                        (placement.start, placement.end, campuses, group.tag, placement.periods)
                    )
                    self.fixed_atoms[person].update(placement.atoms)

    # ------------------------------------------------------------------ variables
    def _variables(self) -> None:
        p, m = self.p, self.m
        self.x: dict[tuple[int, int], object] = {}
        self.z: dict[tuple[int, int, int, int], object] = {}
        # person -> day -> [(literal, placement, group)]
        self.on: dict[tuple[int, int], list[tuple]] = defaultdict(list)
        self.room_use: dict[tuple[int, int], list] = defaultdict(list)
        # person -> day -> [(literal, start, end, campus)]
        self.at: dict[tuple[int, int], list[tuple]] = defaultdict(list)

        for g, events in self.free_by_group.items():
            group = p.groups[g]
            literals = []
            for placement_id in group.placements:
                placement = p.placements[placement_id]
                if any(not self.fixed_atoms[q].isdisjoint(placement.atoms) for q in group.persons):
                    continue
                options = []
                for part in group.parts:
                    usable = [
                        c for c in part.room_classes
                        if all(
                            self.load[(c, a)] < len(p.room_classes[c].room_ids)
                            for a in placement.atoms
                        )
                    ]
                    options.append(usable)
                if not all(options):
                    continue
                x = m.NewBoolVar(f"x{g}_{placement_id}")
                self.x[(g, placement_id)] = x
                literals.append(x)
                cost = group.linear_cost.get(placement_id, 0)
                if cost:
                    self.objective.append(cost * x)
                person_campus: dict[int, dict[int, list]] = defaultdict(lambda: defaultdict(list))
                for i, (part, usable) in enumerate(zip(group.parts, options)):
                    if len(usable) == 1:
                        zs = [x]
                    else:
                        zs = [m.NewBoolVar(f"z{g}_{i}_{placement_id}_{c}") for c in usable]
                        m.Add(sum(zs) == x)
                    for c, z in zip(usable, zs):
                        self.z[(g, i, placement_id, c)] = z
                        for atom in placement.atoms:
                            self.room_use[(c, atom)].append(z)
                        waste = p.seat_waste(part, c) * p.rules.weight_seat_waste
                        if waste:
                            self.objective.append(waste * z)
                        campus = p.room_classes[c].campus
                        for q in (part.faculty, *part.sections):
                            person_campus[q][campus].append((i, z))
                for q in group.persons:
                    self.on[(q, placement.day)].append((x, placement, group))
                    for campus, zs in person_campus[q].items():
                        if len(group.parts_of[q]) == 1:
                            literal = zs[0][1] if len(zs) == 1 else sum(z for _, z in zs)
                        else:  # a section split over several electives
                            literal = m.NewBoolVar("")
                            for _, z in zs:
                                m.AddImplication(z, literal)
                        self.at[(q, placement.day)].append(
                            (literal, placement.start, placement.end, campus)
                        )
            if len(literals) < len(events):
                self.trivially_infeasible = True
            m.Add(sum(literals) == len(events))

    # ------------------------------------------------------------------ people
    def _people(self) -> None:
        for q in sorted(self.touched):
            person = self.p.persons[q]
            days = {d for (who, d) in self.on if who == q}
            for day in sorted(days):
                self._person_day(person, day)

    def _person_day(self, person, day: int) -> None:
        m, rules = self.m, self.p.rules
        moving = self.on[(person.id, day)]
        fixed = self.fixed.get((person.id, day), [])
        is_faculty = person.kind == "faculty"

        # no double booking, stated per elementary time slice
        by_atom = defaultdict(list)
        for x, placement, _ in moving:
            for atom in placement.atoms:
                by_atom[atom].append(x)
        seen = set()
        for literals in by_atom.values():
            key = frozenset(id(v) for v in literals)
            if len(literals) > 1 and key not in seen:
                seen.add(key)
                m.AddAtMostOne(literals)

        # campus travel time
        campuses = {c for (_, _, _, c) in self.at[(person.id, day)]}
        campuses |= {c for item in fixed for c in item[2]}
        if len(campuses) > 1:
            self._travel_and_switches(person, day, fixed, campuses)

        starts, ends = defaultdict(list), defaultdict(list)
        for x, placement, _ in moving:
            starts[placement.start].append(x)
            ends[placement.end].append(x)
        for item in fixed:
            starts[item[0]].append(1)
            ends[item[1]].append(1)

        if rules.max_day_span_minutes and "span" not in self.skip:
            for s, a in starts.items():
                for e, b in ends.items():
                    if e - s > rules.max_day_span_minutes:
                        self._at_most(a + b, 1)

        count = sum(len(pl.periods) * x for x, pl, _ in moving)
        fixed_count = sum(len(item[4]) for item in fixed)
        longest = 24  # upper bound on periods in a day
        if is_faculty:
            if rules.max_continuous_minutes and "continuous" not in self.skip:
                self._continuous(moving, fixed)
            if person.max_periods_per_day and "daily_load" not in self.skip:
                m.Add(count <= max(0, person.max_periods_per_day - fixed_count))

        if not self.optimise:
            return

        weight = rules.weight_faculty_balance if is_faculty else rules.weight_section_balance
        if weight:
            excess = m.NewIntVar(0, longest + fixed_count, "")
            m.Add(excess >= count + fixed_count - person.daily_target)
            self.objective.append(weight * excess)

        if not is_faculty and rules.weight_subject_repeat:
            by_tag = defaultdict(list)
            for x, _, group in moving:
                by_tag[group.tag].append(x)
            for tag, literals in by_tag.items():
                already = sum(1 for item in fixed if item[3] == tag)
                if len(literals) + already > 1:
                    repeat = m.NewIntVar(0, len(literals) + already, "")
                    m.Add(repeat >= sum(literals) + already - 1)
                    self.objective.append(rules.weight_subject_repeat * repeat)

        weight = rules.weight_faculty_gap if is_faculty else rules.weight_student_gap
        if weight:
            self._gaps(person, day, moving, fixed, weight)

    def _travel_and_switches(self, person, day, fixed, campuses) -> None:
        m, rules = self.m, self.p.rules
        by_end, by_start, by_campus = defaultdict(list), defaultdict(list), defaultdict(list)
        entries = list(self.at[(person.id, day)])
        entries += [(1, item[0], item[1], c) for item in fixed for c in item[2]]
        for literal, start, end, campus in entries:
            by_end[(end, campus)].append(literal)
            by_start[(start, campus)].append(literal)
            by_campus[campus].append(literal)
        if rules.campus_travel_minutes and "travel" not in self.skip:
            for (end, a), left in by_end.items():
                for (start, b), right in by_start.items():
                    if a != b and 0 <= start - end < rules.campus_travel_minutes:
                        self._at_most(left + right, 1)
        if self.optimise and rules.weight_campus_switch:
            present = []
            for campus, literals in by_campus.items():
                here = m.NewBoolVar("")
                for literal in literals:
                    m.Add(here >= literal)
                present.append(here)
            switches = m.NewIntVar(0, len(campuses), "")
            m.Add(switches >= sum(present) - 1)
            self.objective.append(rules.weight_campus_switch * switches)

    def _continuous(self, moving, fixed) -> None:
        rules = self.p.rules
        occupied = defaultdict(list)
        for x, placement, _ in moving:
            for period in placement.periods:
                occupied[period].append(x)
        for item in fixed:
            for period in item[4]:
                occupied[period].append(1)
        periods = sorted(occupied)

        def extend(chain, minutes):
            if minutes > rules.max_continuous_minutes:
                self._at_most([v for p in chain for v in occupied[p]], len(chain) - 1)
                return
            _, last_end = chain[-1]
            for period in periods:
                if period[0] >= last_end and period[0] - last_end < rules.min_rest_minutes:
                    extend(chain + [period], minutes + period[1] - period[0])

        for period in periods:
            extend([period], period[1] - period[0])

    def _gaps(self, person, day, moving, fixed, weight) -> None:
        m = self.m
        reference = person.reference.get(day, [])
        if len(reference) < 3:
            return
        sessions = [(x, pl.start, pl.end) for x, pl, _ in moving]
        sessions += [(1, item[0], item[1]) for item in fixed]
        k = len(reference)
        before = [m.NewBoolVar("") for _ in range(k)]
        after = [m.NewBoolVar("") for _ in range(k)]
        ending, starting = defaultdict(list), defaultdict(list)
        for literal, start, end in sessions:
            for i, (p_start, _) in enumerate(reference):
                if end <= p_start:
                    ending[(i, end)].append(literal)
                    break
            for i in range(k - 1, -1, -1):
                if start >= reference[i][1]:
                    starting[(i, start)].append(literal)
                    break
        for (i, _), literals in ending.items():
            m.Add(before[i] >= sum(literals))
        for (i, _), literals in starting.items():
            m.Add(after[i] >= sum(literals))
        for i in range(1, k):
            m.AddImplication(before[i - 1], before[i])
            m.AddImplication(after[i], after[i - 1])
        for i, (p_start, p_end) in enumerate(reference):
            busy = [lit for lit, s, e in sessions if s < p_end and e > p_start]
            if any(isinstance(b, int) for b in busy):
                continue
            idle = m.NewBoolVar("")
            m.Add(idle >= before[i] + after[i] - 1 - sum(busy))
            self.objective.append(weight * idle)

    # ------------------------------------------------------------------ rooms
    def _rooms(self) -> None:
        seen = set()
        for (class_id, atom), literals in self.room_use.items():
            capacity = len(self.p.room_classes[class_id].room_ids) - self.load[(class_id, atom)]
            if len(literals) <= capacity:
                continue
            key = (class_id, capacity, frozenset(id(v) for v in literals))
            if key not in seen:
                seen.add(key)
                self.m.Add(sum(literals) <= capacity)

    def _at_most(self, literals: list, limit: int) -> None:
        constant = sum(v for v in literals if isinstance(v, int))
        variables = [v for v in literals if not isinstance(v, int)]
        if variables:
            self.m.Add(sum(variables) <= max(0, limit - constant))

    # ------------------------------------------------------------------ solving
    def hint(self, assignment: list[Assignment | None]) -> None:
        chosen, rooms = set(), set()
        for event in self.free:
            value = assignment[event]
            if value is None:
                continue
            g = self.p.events[event].group
            chosen.add((g, value[0]))
            for i, class_id in enumerate(value[1]):
                rooms.add((g, i, value[0], class_id))
        for key, x in self.x.items():
            self.m.AddHint(x, key in chosen)
        done = {id(x) for x in self.x.values()}
        for key, z in self.z.items():
            if id(z) not in done:
                self.m.AddHint(z, key in rooms)

    def extract(self, solver) -> dict[int, Assignment]:
        result: dict[int, Assignment] = {}
        for g, events in self.free_by_group.items():
            group = self.p.groups[g]
            times = [t for t in group.placements if (g, t) in self.x and solver.Value(self.x[(g, t)])]
            for event, placement_id in zip(events, times):
                classes = tuple(
                    next(
                        c for c in part.room_classes
                        if (g, i, placement_id, c) in self.z
                        and solver.Value(self.z[(g, i, placement_id, c)])
                    )
                    for i, part in enumerate(group.parts)
                )
                result[event] = (placement_id, classes)
        return result


class _Progress(cp_model.CpSolverSolutionCallback):
    def __init__(self, started, on_progress):
        super().__init__()
        self.started, self.on_progress, self.history = started, on_progress, []

    def on_solution_callback(self):
        elapsed, soft = time.perf_counter() - self.started, int(self.ObjectiveValue())
        self.history.append((elapsed, 0, soft))
        if self.on_progress and self.on_progress(elapsed, 0, soft):
            self.StopSearch()


def make_solver(seconds: float, seed: int = 0, workers: int = WORKERS):
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.05, seconds)
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = seed
    if workers == 1:  # small pieces: a tighter relaxation pays for itself
        solver.parameters.linearization_level = 2
        solver.parameters.symmetry_level = 0
        solver.parameters.cp_model_probing_level = 0
    return solver


def solve_exact(problem: Problem, seconds: float, seed: int = 0, on_progress=None, hint=None):
    """Solve the whole problem in one model. Returns (assignment, status, bound, history)."""
    started = time.perf_counter()
    model = Model(problem)
    if hint:
        model.hint(hint)
    remaining = seconds - (time.perf_counter() - started)
    solver = make_solver(remaining, seed)
    callback = _Progress(started, on_progress)
    status = solver.Solve(model.m, callback)
    name = {
        cp_model.OPTIMAL: "optimal",
        cp_model.FEASIBLE: "feasible",
        cp_model.INFEASIBLE: "infeasible",
    }.get(status, "unknown")
    if name in ("infeasible", "unknown"):
        return None, name, None, callback.history
    found = model.extract(solver)
    assignment = [found.get(e) for e in range(len(problem.events))]
    # Before optimality the solver's own objective can be loose, so record the real score.
    soft = evaluate(problem, assignment)["soft_penalty"]
    callback.history.append((time.perf_counter() - started, 0, soft))
    return assignment, name, solver.BestObjectiveBound(), callback.history


def is_feasible(problem: Problem, seconds: float, skip_rules=frozenset()) -> str:
    """'yes', 'no' (proved impossible) or 'unknown' within the time limit."""
    model = Model(problem, optimise=False, skip_rules=frozenset(skip_rules))
    if model.trivially_infeasible:
        return "no"
    status = make_solver(seconds).Solve(model.m)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return "yes"
    return "no" if status == cp_model.INFEASIBLE else "unknown"
