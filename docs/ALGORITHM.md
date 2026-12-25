# Scheduling methods

## The problem as the methods see it

- **Session**: something to place. Parallel electives of a basket are one session with several parts, and a joint class is one session with several sections.
- **Placement**: a day and a run of consecutive periods.
- **Room class**: rooms that are interchangeable (same type, size and campus). Methods choose a class; real rooms are given out afterwards, which is always possible because the number in use never exceeds the class.

A timetable gives every session a placement and a room class. Moving one session changes only a few terms of the cost, so a move is evaluated without scoring the whole timetable again (`State` in `evaluate.py`).

## Baselines

| Method | How it works | Parameters |
|---|---|---|
| Greedy | Hardest session first, into the cheapest legal slot | none, deterministic |
| Simulated annealing | Starts from greedy; moves or swaps sessions; accepts worse ones with probability exp(−Δ/T) | T from 40 to 0.4, geometric; hard violation = 60 |
| Genetic algorithm | Direct encoding, tournament selection, uniform crossover per course, mutation, elitism; one greedy individual | population 40, elite 2, tournament 3, crossover 0.9 |
| CP-SAT | One exact model of all rules with OR-Tools; can prove optimality | all CPU cores |

## Proposed method: OptiSched hybrid

Conflict-guided repair, then annealing, then CP-SAT on the costliest parts of the week.

```
S <- greedy timetable
if S breaks a hard rule:                                   # 1. repair
    take out every session involved in a violation
    while a session e is unplaced:                         # prefer those pushed out most often
        t <- time with the least (new violations + memory[e, t] + small soft cost)
        place e at t and push out what now clashes
        memory[pushed session, its old time] += 1          # do not repeat the same fight
    if time for repair is over: complete with a CP-SAT feasibility model
S <- annealing from S at low temperature                   # 2. polish, a quarter of the time left
while time remains:                                        # 3. improve
    operator <- person, day, pair or random, by recent gain per second
    N <- sessions around an expensive person-day, chosen by the operator
    S' <- CP-SAT solution for N, everything else fixed     # one piece per CPU core
    if S' is legal and cost(S') <= cost(S): S <- S'
    grow N if CP-SAT proved optimality quickly, shrink it if CP-SAT ran out of time
    after 30 pieces without improvement: allow 1.5 times more time per piece
return S
```

| Parameter | Value | Meaning |
|---|---|---|
| Time limit | set by the user | The only stopping condition besides a proven optimum, penalty 0, or the Stop button |
| `POLISH_SHARE` | 0.25 | Share of the remaining time for step 2 |
| `HEAT` | 8 | Start temperature of step 2; low, because the start is already good |
| `START_SIZE`, `MAX_SIZE` | 10, 80 | Sessions in one piece |
| `PIECE_SECONDS`, `LONGEST_PIECE` | 0.25 s, 2 s | Time limit of one piece at the start, and the most it grows to |
| `PATIENCE` | 30 | Pieces without improvement before the limit grows |
| Repair share | 35 %, at most 20 s | Longest time for step 1 |

These values were chosen on generated universities with data seeds 7, 8 and 9. The experiments use others.

**Automatic**, the default in the app, uses CP-SAT alone up to 45 sessions, where it can often prove the optimum, and the hybrid above that.

## When no timetable exists

CP-SAT can prove that. The engine then relaxes one rule at a time and reports which one is responsible, for example the travel time between campuses.

## Modules

`solve(problem, SolveOptions(method, seconds, seed))` in `engine.py` is the single entry point. A new method needs one function that returns an assignment and a line in `ALGORITHMS`; the app, the comparison screen and the benchmark then offer it.
