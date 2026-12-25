# Experiments

## Summary

In 30 seconds on a machine with two CPU cores, the proposed hybrid produced a conflict-free timetable in every one of 20 runs. Its penalty was lower than simulated annealing in 20 of 20 comparisons, and lower than the exact CP-SAT model in 19 of 20. For 54 sections its median penalty is 30 % below annealing, the next best method.

![Median penalty per method and size](results/penalty.svg)

*Median penalty, lower is better. Each panel has its own scale.*

## Setup

- **Data**: 20 generated universities, 5 for each instance, all with two campuses, joint classes, electives and labs. *Tight* is the medium size with six periods a day and barely enough classrooms.
- **Fairness**: in each run all methods get the same university, rules, scoring, random seed, time limit and machine, one after the other.
- **No tuning on the test data**: parameters were chosen on data seeds 7 to 9. The experiment uses seeds 201 to 205.
- **Checks**: every conflict-free timetable was confirmed by the independent validator and scored a second time from its rows. No difference occurred.
- **Machine**: 2 CPU cores, Linux x86_64, Python 3.13, OR-Tools 9.15. 30 s for each run.

## Results

| Instance | Method | Conflict-free | Penalty, median (best to worst) | Conflict-free after | Hybrid better in |
|---|---|---|---|---|---|
| **Small** | **OptiSched hybrid** | 5 of 5 | **194** (176 to 247) | 0.1 s | |
| 15 sections, 248 sessions | CP-SAT | 5 of 5 | 240 (206 to 288) | 1.9 s | 4 of 5 |
| | Simulated annealing | 5 of 5 | 261 (254 to 280) | 0.1 s | 5 of 5 |
| | Genetic algorithm | 5 of 5 | 499 (488 to 608) | 0.5 s | 5 of 5 |
| | Greedy | 5 of 5 | 785 (722 to 883) | 0.1 s | 5 of 5 |
| **Medium** | **OptiSched hybrid** | 5 of 5 | **391** (367 to 450) | 0.3 s | |
| 27 sections, 449 sessions | Simulated annealing | 5 of 5 | 516 (482 to 616) | 0.2 s | 5 of 5 |
| | CP-SAT | 5 of 5 | 764 (684 to 917) | 3.5 s | 5 of 5 |
| | Genetic algorithm | 5 of 5 | 1205 (1136 to 1297) | 1.0 s | 5 of 5 |
| | Greedy | 5 of 5 | 1422 (1310 to 1478) | 0.3 s | 5 of 5 |
| **Large** | **OptiSched hybrid** | 5 of 5 | **1017** (998 to 1094) | 0.5 s | |
| 54 sections, 898 sessions | Simulated annealing | 5 of 5 | 1460 (1416 to 1527) | 0.5 s | 5 of 5 |
| | CP-SAT | 5 of 5 | 2668 (2565 to 3696) | 8.6 s | 5 of 5 |
| | Genetic algorithm | 5 of 5 | 2742 (2610 to 2936) | 1.9 s | 5 of 5 |
| | Greedy | 5 of 5 | 2906 (2778 to 3111) | 0.5 s | 5 of 5 |
| **Tight** | **OptiSched hybrid** | 5 of 5 | **765** (734 to 883) | 0.2 s | |
| 27 sections, 449 sessions | Simulated annealing | 4 of 5 | 895 (848 to 920) | 8.1 s | 5 of 5 |
| | CP-SAT | 5 of 5 | 1138 (1041 to 1248) | 1.8 s | 5 of 5 |
| | Genetic algorithm | 4 of 5 | 1662 (1617 to 1833) | 9.6 s | 5 of 5 |
| | Greedy | 0 of 5 | – | – | 5 of 5 |

Medians and times are for the conflict-free runs. Annealing and the genetic algorithm start from the greedy timetable, so where greedy is already conflict-free, so are they.

### How long it takes

![Penalty over time for 54 sections](results/convergence.svg)

*CP-SAT's first solutions are above the top of the scale.*

On the large instance the hybrid is as good after 14 s as annealing is after 30 s, and as good after 4 s as CP-SAT or the genetic algorithm after 30 s.

Annealing cools down over its whole time limit, so it improves late by design. With a shorter limit it would finish earlier, with a worse result.

### One section at a time

Each of the 27 sections of the demo university was also generated alone with the automatic method and a limit of 10 s. A joint class brings its partner sections with it. All 15 runs with up to 45 sessions were solved to **proven optimality** in 0.2 to 9.7 s. The other 12 used the hybrid and the full time.

## What each part contributes

Parts of the hybrid were switched off on two instances:

| Variant | Medium, median | Tight, median |
|---|---|---|
| Complete | 391 | 765 |
| Without the CP-SAT pieces | 546 | 890 |
| Without annealing | 464 | 784 |
| Pieces chosen at random | 393 | 749 |

- The **CP-SAT pieces** matter most: without them the penalty is 40 % higher on the medium and 16 % higher on the tight instance.
- **Annealing** helps on the medium instance (better in 5 of 5) and makes no clear difference on the tight one (3 of 5).
- **Choosing pieces around expensive days brings no benefit** over random clusters of related sessions (better in 2 of 10 runs). This part could be removed.
- **Conflict-guided repair** shows on the tight instance, where greedy always fails: a conflict-free timetable after 0.2 s, against medians of 1.8 s for CP-SAT, 8 s for annealing and 10 s for the genetic algorithm.

An earlier version used longer pieces and gave annealing half of the time. An ablation on data seeds 101 to 105 ([raw results](results/earlier)) showed that this did not pay off, which led to the present parameters. That is why the final experiment uses new universities.

## Compared with the project's first solver

Both ran on the team's original sample data (20 sections, 286 periods, one campus). The first solver is commit `644c78a` on `master`.

| 30 s limit | First solver | OptiSched |
|---|---|---|
| Double bookings | 0 | 0 |
| Broken university rules | 8 | 0 |
| Idle periods for students, all sections, per week | 184 | 0 |
| Idle periods for faculty | 68 | 37 |
| Same subject twice in a day | 47 | 0 |

The first solver was never told about these rules and qualities; it only balanced the days and preferred early periods. The table shows what the new constraints and objective add, not that its search was poor. The limits per teacher in the sample data were lifted, because some teachers have more periods than their own limit allows.

On the two-campus demo university (27 sections) the first solver found no timetable within 30 s. It has no joint classes or electives, so it must place them separately, which makes the task harder for it. OptiSched was conflict-free in all runs of that size.

## Limitations

- **Synthetic data.** No real Alliance University data was available. Real data may be tighter, less regular or contain errors. The experiment should be repeated when the dataset arrives.
- **Five runs per instance.** Enough for differences as large as these, not for small ones.
- **One small machine and one time limit.** CP-SAT gains most from more cores. With hours instead of seconds the exact model would do better, and it alone can prove optimality.
- **Our own baselines.** They follow the textbook form with reasonable parameters, but a specialist could tune them further. All methods except CP-SAT's core are written in Python; a compiled annealing would make more moves in the same time.
- **The weights are ours.** A different weighting changes the penalties and could change the ranking.
- **Not covered**: practical batches that split one section over several labs at once, choosing the teacher for a course, changing rooms during a term for a single date, and exams.

## Repeat it

```bash
cd backend
python -m scripts.benchmark --out ../docs/results     # about one hour
python -m scripts.plot_results ../docs/results        # needs matplotlib

git worktree add /tmp/original 644c78a
python -m scripts.compare_with_original /tmp/original --out ../docs/results/original-sample-data.json --seconds 10 30
```

All raw results are in [results/](results): `runs.csv` has one line per run and `history.csv` the best result over time. **Compare methods** in the app runs the same comparison on your own data.
