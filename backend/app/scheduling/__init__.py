"""OptiSched scheduling engine.

The engine is split so an algorithm can be replaced without touching anything else:

    problem.py       what has to be scheduled (sessions, people, rooms, time)
    evaluate.py      the single definition of every hard and soft constraint
    constructive.py  baseline 1: deterministic greedy construction
    annealing.py     baseline 2: simulated annealing
    genetic.py       baseline 3: genetic algorithm
    cpsat.py         exact model (also used as the sub-solver of the hybrid)
    hybrid.py        proposed method: conflict-guided repair + CP-SAT neighbourhoods
    engine.py        algorithm registry and `solve()`

Nothing in this package knows about FastAPI or the database.
"""

from app.scheduling.engine import ALGORITHMS, SolveOptions, solve
from app.scheduling.evaluate import evaluate
from app.scheduling.problem import Problem, Rules, Solution

__all__ = ["ALGORITHMS", "Problem", "Rules", "Solution", "SolveOptions", "evaluate", "solve"]
