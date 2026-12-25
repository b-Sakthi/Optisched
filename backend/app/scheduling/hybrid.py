"""Proposed method: Conflict-Guided Repair with CP-SAT Large Neighbourhood Search.

Pseudocode
----------
    S <- greedy timetable; take out every session involved in a violation
    # Phase 1: conflict-guided repair (find a timetable that breaks no hard rule)
    while a session is unplaced:
        e <- an unplaced session, preferring those that keep being pushed out
        t <- the time that minimises  new violations + memory[e, t] + small soft cost
        place e at t; push out the sessions that now clash with it
        memory[pushed session, its old time] += 1      # do not repeat the same fight
        if stuck: hand the rest to CP-SAT as a pure feasibility problem
    # Phase 2: annealing polish (a quarter of the remaining time, started at a low temperature)
    S <- best timetable found by simulated annealing from S
    # Phase 3: large neighbourhood search (one CP-SAT piece per CPU core at a time)
    while time remains:
        N <- sessions around the most expensive person-day, chosen by an adaptive operator
        S' <- CP-SAT solution for N with everything else fixed
        if S' is legal and cost(S') <= cost(S): S <- S'
        grow N when CP-SAT proves optimality quickly, shrink it when CP-SAT runs out of time
        allow more time per piece when many pieces in a row bring no improvement

Why it is efficient: repair works only on the sessions that are in conflict, so a legal
timetable appears early; annealing makes many cheap improvements; and CP-SAT is only asked to
solve small, well-chosen pieces, so the method keeps improving on timetables that are too
large to solve in one model. docs/EXPERIMENTS.md measures what each phase contributes.
"""

from __future__ import annotations

import random
import time
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from ortools.sat.python import cp_model

from app.scheduling.annealing import anneal
from app.scheduling.constructive import construct, difficulty_order
from app.scheduling.cpsat import WORKERS, Model, make_solver
from app.scheduling.evaluate import State
from app.scheduling.problem import Problem

OPERATORS = ("person", "day", "pair", "random")
START_SIZE = 10  # sessions in one neighbourhood; adapts during the search
MAX_SIZE = 80
PIECE_SECONDS = 0.25  # time limit for one neighbourhood at the start
LONGEST_PIECE = 2.0  # the limit grows up to this when improvements become rare
PATIENCE = 30  # neighbourhoods without improvement before the limit grows
POLISH_SHARE = 0.25  # part of the time budget used for the annealing polish
HEAT = 8.0  # start temperature of the polish; low, because the start is already good


class Hybrid:
    def __init__(self, problem: Problem, seconds: float, seed: int = 0, on_progress=None):
        self.p = problem
        self.seconds = seconds
        self.rng = random.Random(seed)
        self.seed = seed
        self.on_progress = on_progress
        self.started = time.perf_counter()
        self.iterations = 0
        self.history: list[tuple[float, int, int]] = []
        self.stopped = False
        self.proved_optimal = False
        self.proved_infeasible = False
        self.events_of = defaultdict(set)
        for event in problem.events:
            for person in problem.groups[event.group].persons:
                self.events_of[person].add(event.id)

    def elapsed(self) -> float:
        return time.perf_counter() - self.started

    def report(self, state: State) -> None:
        if not self.history or (state.hard, state.soft) < self.history[-1][1:]:
            self.history.append((self.elapsed(), state.hard, state.soft))
        if self.on_progress and self.on_progress(self.elapsed(), state.hard, state.soft):
            self.stopped = True

    # ------------------------------------------------------------------ phase 1
    def repair(self, state: State, deadline: float) -> bool:
        p, rng = self.p, self.rng
        for event in sorted(state.conflicted_events()):
            if state.assignment[event] is None:
                continue
            before = state.hard
            value = state.remove(event)
            if state.hard >= before + 1:  # it was not causing any violation after all
                state.place(event, value)
        order = {event: rank for rank, event in enumerate(difficulty_order(p))}
        unplaced = {e for e, v in enumerate(state.assignment) if v is None}
        memory: dict[tuple[int, int], float] = defaultdict(float)
        pushed: dict[int, int] = defaultdict(int)

        while unplaced and self.elapsed() < deadline and not self.stopped:
            self.iterations += 1
            event = max(unplaced, key=lambda e: (pushed[e] + rng.random() * 2, -order[e]))
            unplaced.discard(event)
            base = state.hard - 1
            best, best_score = None, None
            for placement_id in state.group_of[event].placements:
                value = (placement_id, state.best_classes(event, placement_id))
                state.place(event, value)
                score = (
                    (state.hard - base)
                    + memory[(event, placement_id)]
                    + state.soft / 2000
                    + rng.random() * 0.01
                )
                state.remove(event)
                if best_score is None or score < best_score:
                    best, best_score = value, score
            if best is None:
                return False
            state.place(event, best)
            for loser in self._push_out(state, event, memory):
                unplaced.add(loser)
                pushed[loser] += 1
            if self.iterations % 100 == 0:
                self.report(state)
        return not unplaced

    def _push_out(self, state: State, event: int, memory) -> list[int]:
        """Remove sessions until `event` no longer breaks a hard rule."""
        losers = []
        placement = self.p.placements[state.assignment[event][0]]
        classes = state.assignment[event][1]

        def expel(candidates):
            choices = []
            for other in candidates:
                old = state.assignment[other]
                state.remove(other)
                choices.append((state.hard, -memory[(other, old[0])], self.rng.random(), other))
                state.place(other, old)
            other = min(choices)[3]
            memory[(other, state.assignment[other][0])] += 1
            state.remove(other)
            losers.append(other)

        for person in state.group_of[event].persons:
            while state.day_cost[person * 7 + placement.day][0] > 0:
                others = [e for e in state.events_on(person, placement.day) if e != event]
                if not others:  # clashes with a fixed session: give up on this time
                    memory[(event, placement.id)] += 5
                    state.remove(event)
                    losers.append(event)
                    return losers
                expel(others)
        for class_id in set(classes):
            for atom in placement.atoms:
                while state.room_load[class_id][atom] > state.capacity[class_id]:
                    others = [
                        e for e, value in enumerate(state.assignment)
                        if e != event and value is not None and class_id in value[1]
                        and atom in self.p.placements[value[0]].atoms
                    ]
                    if not others:
                        memory[(event, placement.id)] += 5
                        state.remove(event)
                        losers.append(event)
                        return losers
                    expel(others)
        return losers

    def complete_with_cpsat(self, state: State, seconds: float) -> State | None:
        """Finish an unfinished repair with a pure feasibility model."""
        model = Model(self.p, optimise=False)
        model.hint(state.assignment)
        solver = make_solver(seconds, self.seed)
        status = solver.Solve(model.m)
        if status == cp_model.INFEASIBLE:
            self.proved_infeasible = True
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None
        found = model.extract(solver)
        return State(self.p, [found.get(e) for e in range(len(self.p.events))])

    # ------------------------------------------------------------------ phase 2
    def _expand(self, seeds, size: int) -> set[int]:
        """Grow a set of sessions through shared sections and teachers."""
        chosen, frontier = set(), list(seeds)
        self.rng.shuffle(frontier)
        while frontier and len(chosen) < size:
            event = frontier.pop(0)
            if event in chosen:
                continue
            chosen.add(event)
            persons = list(self.p.groups[self.p.events[event].group].persons)
            related = self.events_of[self.rng.choice(persons)] - chosen
            sample = sorted(related)
            self.rng.shuffle(sample)
            frontier.extend(sample[: max(3, size // 6)])
        return chosen

    def neighbourhood(self, state: State, operator: str, size: int) -> set[int]:
        rng = self.rng
        n = len(self.p.events)
        if size >= n:
            return set(range(n))
        expensive = [(soft, key) for key, (_, soft) in enumerate(state.day_cost) if soft]
        if operator != "random" and expensive:
            weights = [soft for soft, _ in expensive]
            person, day = divmod(rng.choices([key for _, key in expensive], weights)[0], 7)
        else:
            person, day = rng.choice(list(self.events_of)), None
        if operator == "person":
            return self._expand(sorted(self.events_of[person]), size)
        if operator == "day" and day is not None:
            on_day = [
                e for e, v in enumerate(state.assignment)
                if self.p.placements[v[0]].day == day
            ]
            mine = state.events_on(person, day)
            rng.shuffle(on_day)
            other_days = sorted(self.events_of[person])
            return set((mine + other_days + on_day)[:size])
        if operator == "pair" and day is not None:
            partners = {
                q for e in self.events_of[person]
                for q in self.p.groups[self.p.events[e].group].persons if q != person
            }
            chosen = set(self.events_of[person])
            partners = sorted(partners)
            rng.shuffle(partners)
            for q in partners:
                if len(chosen) >= size:
                    break
                chosen |= self.events_of[q]
            chosen = sorted(chosen)
            rng.shuffle(chosen)
            return set(chosen[: int(size * 1.3)])
        return self._expand([rng.randrange(n)], size)

    def polish(self, state: State, until: float) -> State:
        """Short annealing run: cheap, broad improvement before the exact neighbourhoods."""
        seconds = until - self.elapsed()
        if seconds < 0.2 or self.stopped:
            return state
        offset = self.elapsed()

        def progress(elapsed, hard, soft):
            if self.on_progress and self.on_progress(offset + elapsed, hard, soft):
                self.stopped = True
            return self.stopped

        best, steps, history = anneal(self.p, seconds, self.seed, progress, state, HEAT)
        self.iterations += steps
        self.history.extend((offset + t, hard, soft) for t, hard, soft in history[1:])
        return State(self.p, best)

    def _solve_piece(self, assignment, free: set[int], limit: float, seed: int):
        """Runs in a worker thread; CP-SAT releases the interpreter while it solves."""
        model = Model(self.p, assignment, free)
        model.hint(assignment)
        solver = make_solver(limit, seed, workers=1)
        started = time.perf_counter()
        status = solver.Solve(model.m)
        spent = time.perf_counter() - started
        found = {}
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            found = model.extract(solver)
        return found, status == cp_model.OPTIMAL, spent

    def improve(self, state: State) -> State:
        """Large neighbourhood search on every CPU core at once.

        Pieces solved at the same time never share a person. They may still compete for the
        same room, so a result is applied only if the whole timetable stays legal.
        """
        n = len(self.p.events)
        size = {name: float(START_SIZE) for name in OPERATORS}
        value = {name: 50.0 for name in OPERATORS}  # expected gain per second
        limit, idle = PIECE_SECONDS, 0
        running: dict = {}
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            while True:
                left = self.seconds - self.elapsed()
                open_for_more = left > 0.15 and not self.stopped and state.soft > 0
                attempts = 0
                while open_for_more and len(running) < WORKERS and attempts < 8:
                    attempts += 1
                    names = list(OPERATORS)
                    operator = self.rng.choices(names, [value[o] + 3.0 for o in names])[0]
                    free = self.neighbourhood(state, operator, min(n, int(size[operator])))
                    people = {
                        q for e in free for q in self.p.groups[self.p.events[e].group].persons
                    }
                    if any(people & other[2] for other in running.values()):
                        continue
                    task = pool.submit(
                        self._solve_piece, list(state.assignment), free,
                        min(left, limit), self.rng.randrange(1 << 30),
                    )
                    running[task] = (operator, free, people)
                if not running:
                    if open_for_more:
                        continue
                    break
                done, _ = wait(running, timeout=0.5, return_when=FIRST_COMPLETED)
                for task in done:
                    operator, free, _ = running.pop(task)
                    found, optimal, spent = task.result()
                    self.iterations += 1
                    gained = self._apply(state, found) if found else 0
                    value[operator] = 0.8 * value[operator] + 0.2 * gained / max(spent, 0.02)
                    idle = 0 if gained else idle + 1
                    if idle >= PATIENCE:
                        limit, idle = min(LONGEST_PIECE, limit * 1.5), 0
                    if optimal and spent < 0.5 * limit:
                        size[operator] = min(n, MAX_SIZE, size[operator] + (0.5 if gained else 1.5))
                    elif not optimal:
                        size[operator] = max(8, size[operator] * 0.85)
                    self.report(state)
        return state

    def _apply(self, state: State, found: dict) -> int:
        before = (state.hard, state.soft)
        old = {e: state.remove(e) for e in found}
        for event, new in found.items():
            state.place(event, new)
        if (state.hard, state.soft) > before:
            for event in found:
                state.remove(event)
            for event, value in old.items():
                state.place(event, value)
        return before[1] - state.soft

    def run(self) -> State:
        state = construct(self.p)
        self.report(state)
        if state.hard:
            share = min(0.35 * self.seconds, 20)
            if not self.repair(state, share) and not self.stopped:
                remaining = self.seconds - self.elapsed()
                completed = self.complete_with_cpsat(state, max(0.5, 0.7 * remaining))
                if completed is None:
                    self.report(state)
                    return state
                state = completed
        self.report(state)
        left = self.seconds - self.elapsed()
        state = self.polish(state, self.elapsed() + POLISH_SHARE * left)
        return self.improve(state)
