"""Baseline 1: deterministic greedy construction.

Sessions are placed one at a time, hardest first, into the cheapest slot that breaks no
hard rule. A session that has no legal slot left goes to the least harmful one, so the
result shows exactly where a simple method runs into conflicts.
"""

from __future__ import annotations

from app.scheduling.evaluate import State
from app.scheduling.problem import Problem


def difficulty_order(problem: Problem) -> list[int]:
    """Hardest sessions first: few options, long blocks, many people, busy people."""

    def key(event):
        group = problem.groups[event.group]
        options = len(group.placements) * min(len(p.room_classes) for p in group.parts)
        busiest = max(problem.persons[p].weekly_periods for p in group.persons)
        return (-group.duration * len(group.persons), options, -busiest, event.id)

    return [e.id for e in sorted(problem.events, key=key)]


def construct(problem: Problem, deadline=None) -> State:
    state = State(problem)
    for event in difficulty_order(problem):
        best_value, best_cost = None, None
        for placement_id in state.group_of[event].placements:
            value = (placement_id, state.best_classes(event, placement_id))
            state.place(event, value)
            cost = state.total
            state.remove(event)
            if best_cost is None or cost < best_cost:
                best_value, best_cost = value, cost
        if best_value is not None:
            state.place(event, best_value)
    return state
