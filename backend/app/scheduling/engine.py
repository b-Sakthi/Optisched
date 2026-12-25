"""Algorithm registry and the single entry point `solve()`."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import Callable

from app.scheduling import cpsat
from app.scheduling.annealing import anneal
from app.scheduling.constructive import construct
from app.scheduling.genetic import evolve
from app.scheduling.hybrid import Hybrid
from app.scheduling.problem import Problem, Solution

ALGORITHMS = {
    "auto": {
        "name": "Automatic (recommended)",
        "kind": "proposed",
        "description": "Solves small timetables to proven optimality and uses the OptiSched "
        "hybrid for departments and the whole university.",
    },
    "hybrid": {
        "name": "OptiSched hybrid",
        "kind": "proposed",
        "description": "Conflict-guided repair, then CP-SAT on the costliest parts of the week.",
    },
    "cpsat": {
        "name": "CP-SAT (exact)",
        "kind": "exact",
        "description": "One constraint model for everything. Can prove optimality; slows down "
        "as the timetable grows.",
    },
    "annealing": {
        "name": "Simulated annealing",
        "kind": "baseline",
        "description": "Classic local search baseline from the literature.",
    },
    "genetic": {
        "name": "Genetic algorithm",
        "kind": "baseline",
        "description": "Classic population-based baseline from the literature.",
    },
    "greedy": {
        "name": "Greedy construction",
        "kind": "baseline",
        "description": "Places the hardest sessions first. Instant, no optimisation.",
    },
}

SMALL_PROBLEM = 45  # sessions; below this the exact model normally proves optimality


@dataclass
class SolveOptions:
    algorithm: str = "auto"
    seconds: float = 10.0
    seed: int = 1
    on_progress: Callable[[float, int, int], bool] | None = None  # return True to stop


def solve(problem: Problem, options: SolveOptions | None = None) -> Solution:
    o = options or SolveOptions()
    if o.algorithm not in ALGORITHMS:
        raise ValueError(f"Unknown algorithm '{o.algorithm}'")
    algorithm = o.algorithm
    if algorithm == "auto":
        algorithm = "cpsat" if len(problem.events) <= SMALL_PROBLEM else "hybrid"
        solution = solve(problem, replace(o, algorithm=algorithm))
        if solution.status == "unknown" and algorithm == "cpsat":
            solution = solve(problem, replace(o, algorithm="hybrid"))
        return solution

    started = time.perf_counter()
    if algorithm == "cpsat":
        assignment, status, bound, history = cpsat.solve_exact(
            problem, o.seconds, o.seed, o.on_progress
        )
        return Solution(
            assignment or [None] * len(problem.events), status, algorithm,
            time.perf_counter() - started, len(history), history, bound,
        )
    if algorithm == "hybrid":
        search = Hybrid(problem, o.seconds, o.seed, o.on_progress)
        state = search.run()
        if state.hard:
            status = "infeasible" if search.proved_infeasible else "unknown"
        else:
            status = "optimal" if search.proved_optimal else "feasible"
        return Solution(
            list(state.assignment), status, algorithm,
            time.perf_counter() - started, search.iterations, search.history,
        )
    if algorithm == "greedy":
        state = construct(problem)
        seconds = time.perf_counter() - started
        return Solution(
            list(state.assignment), "unknown" if state.hard else "feasible", algorithm,
            seconds, len(problem.events), [(seconds, state.hard, state.soft)],
        )
    run = anneal if algorithm == "annealing" else evolve
    assignment, iterations, history = run(problem, o.seconds, o.seed, o.on_progress)
    status = "unknown" if history[-1][1] else "feasible"
    return Solution(
        assignment, status, algorithm, time.perf_counter() - started, iterations, history
    )


RULE_LABELS = {
    "travel": "the travel time needed between campuses",
    "span": "the maximum length of a working day",
    "continuous": "the limit on continuous teaching hours",
    "daily_load": "the maximum periods per day for a faculty member",
}


def explain_infeasible(problem: Problem, seconds_per_test: float = 4.0) -> list[str]:
    """Which single rule, if relaxed, would make a timetable possible?"""
    if cpsat.is_feasible(problem, seconds_per_test, cpsat.RULE_FAMILIES) == "no":
        return []
    return [
        label for rule, label in RULE_LABELS.items()
        if cpsat.is_feasible(problem, seconds_per_test, {rule}) == "yes"
    ]
