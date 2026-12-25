"""Baseline 2: simulated annealing.

Starts from the greedy timetable. Each step moves one random session (or swaps the times
of two) and accepts a worse timetable with probability exp(-delta / temperature). The
temperature falls geometrically over the time budget.
"""

from __future__ import annotations

import math
import random
import time

from app.scheduling.constructive import construct
from app.scheduling.problem import Problem

HARD = 60  # weight of a hard violation while annealing, small enough to cross barriers


def anneal(
    problem: Problem, seconds: float, seed: int = 0, on_progress=None,
    start=None, heat: float = 40.0,
):
    rng = random.Random(seed)
    started = time.perf_counter()
    state = start or construct(problem)
    n = len(problem.events)
    best, best_key = list(state.assignment), (state.hard, state.soft)
    history = [(time.perf_counter() - started, *best_key)]
    t_start, t_end = heat, 0.4
    temperature, steps = t_start, 0
    current = state.hard * HARD + state.soft

    while True:
        if steps % 64 == 0:
            elapsed = time.perf_counter() - started
            if elapsed >= seconds:
                break
            temperature = t_start * (t_end / t_start) ** (elapsed / seconds)
            if on_progress and steps % 4096 == 0:
                if on_progress(elapsed, best_key[0], best_key[1]):
                    break
        steps += 1
        a = rng.randrange(n)
        group = state.group_of[a]
        undo = [(a, state.assignment[a])]
        if rng.random() < 0.3:
            b = rng.randrange(n)
            other = state.group_of[b]
            old_a, old_b = state.assignment[a], state.assignment[b]
            if (
                a == b
                or old_a is None
                or old_b is None
                or old_a[0] == old_b[0]
                or old_b[0] not in group.linear_cost
                or old_a[0] not in other.linear_cost
            ):
                continue
            undo.append((b, old_b))
            state.remove(a)
            state.remove(b)
            state.place(a, (old_b[0], state.best_classes(a, old_b[0])))
            state.place(b, (old_a[0], state.best_classes(b, old_a[0])))
        else:
            if not group.placements:
                continue
            placement_id = rng.choice(group.placements)
            if state.assignment[a] is not None:
                state.remove(a)
            state.place(a, (placement_id, state.best_classes(a, placement_id)))

        candidate = state.hard * HARD + state.soft
        delta = candidate - current
        if delta <= 0 or rng.random() < math.exp(-delta / temperature):
            current = candidate
            key = (state.hard, state.soft)
            if key < best_key:
                best, best_key = list(state.assignment), key
                history.append((time.perf_counter() - started, *key))
        else:
            for event, _ in undo:
                state.remove(event)
            for event, value in undo:
                if value is not None:
                    state.place(event, value)
    return best, steps, history
