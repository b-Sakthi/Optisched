Machine: 2 CPU cores, Linux x86_64, Python 3.13.18, OR-Tools 9.15.6755. Time limit 30 s per run, 5 runs per method and instance.

### Small

15 sections, 248 to 248 weekly sessions.

| Method | Conflict-free runs | Penalty, median (best to worst) | First conflict-free after | Hybrid better in | Hybrid as good after |
|---|---|---|---|---|---|
| OptiSched hybrid | 5 of 5 | 194 (176 to 247) | 0.1 s | – | – |
| CP-SAT (exact) | 5 of 5 | 240 (206 to 288) | 1.86 s | 4 of 5 | 4 of 5 runs |
| Simulated annealing | 5 of 5 | 261 (254 to 280) | 0.1 s | 5 of 5 | 7.97 s |
| Genetic algorithm | 5 of 5 | 499 (488 to 608) | 0.47 s | 5 of 5 | 2.89 s |
| Greedy construction | 5 of 5 | 785 (722 to 883) | 0.1 s | 5 of 5 | 0.1 s |

### Medium

27 sections, 449 to 449 weekly sessions.

| Method | Conflict-free runs | Penalty, median (best to worst) | First conflict-free after | Hybrid better in | Hybrid as good after |
|---|---|---|---|---|---|
| OptiSched hybrid | 5 of 5 | 391 (367 to 450) | 0.3 s | – | – |
| Hybrid with random pieces | 5 of 5 | 393 (383 to 434) | 0.19 s | 2 of 5 | 2 of 5 runs |
| Hybrid without annealing | 5 of 5 | 464 (438 to 471) | 0.19 s | 5 of 5 | 17.18 s |
| Simulated annealing | 5 of 5 | 516 (482 to 616) | 0.18 s | 5 of 5 | 14.42 s |
| Hybrid without CP-SAT pieces | 5 of 5 | 546 (495 to 603) | 0.31 s | 5 of 5 | 8.55 s |
| CP-SAT (exact) | 5 of 5 | 764 (684 to 917) | 3.53 s | 5 of 5 | 6.97 s |
| Genetic algorithm | 5 of 5 | 1205 (1136 to 1297) | 0.98 s | 5 of 5 | 3.35 s |
| Greedy construction | 5 of 5 | 1422 (1310 to 1478) | 0.27 s | 5 of 5 | 0.3 s |

### Large

54 sections, 898 to 898 weekly sessions.

| Method | Conflict-free runs | Penalty, median (best to worst) | First conflict-free after | Hybrid better in | Hybrid as good after |
|---|---|---|---|---|---|
| OptiSched hybrid | 5 of 5 | 1017 (998 to 1094) | 0.46 s | – | – |
| Simulated annealing | 5 of 5 | 1460 (1416 to 1527) | 0.52 s | 5 of 5 | 13.91 s |
| CP-SAT (exact) | 5 of 5 | 2668 (2565 to 3696) | 8.6 s | 5 of 5 | 3.54 s |
| Genetic algorithm | 5 of 5 | 2742 (2610 to 2936) | 1.92 s | 5 of 5 | 3.54 s |
| Greedy construction | 5 of 5 | 2906 (2778 to 3111) | 0.45 s | 5 of 5 | 0.46 s |

### Tight

27 sections, 449 to 449 weekly sessions.

| Method | Conflict-free runs | Penalty, median (best to worst) | First conflict-free after | Hybrid better in | Hybrid as good after |
|---|---|---|---|---|---|
| Hybrid with random pieces | 5 of 5 | 749 (702 to 795) | 0.13 s | 0 of 5 | 0 of 5 runs |
| OptiSched hybrid | 5 of 5 | 765 (734 to 883) | 0.22 s | – | – |
| Hybrid without annealing | 5 of 5 | 784 (737 to 849) | 0.2 s | 3 of 5 | 3 of 5 runs |
| Hybrid without CP-SAT pieces | 5 of 5 | 890 (843 to 1014) | 0.13 s | 4 of 5 | 4 of 5 runs |
| Simulated annealing | 4 of 5 | 895 (848 to 920) | 8.09 s | 5 of 5 | 13.52 s |
| CP-SAT (exact) | 5 of 5 | 1138 (1041 to 1248) | 1.83 s | 5 of 5 | 5.73 s |
| Genetic algorithm | 4 of 5 | 1662 (1617 to 1833) | 9.57 s | 5 of 5 | 1.73 s |
| Greedy construction | 0 of 5 | none | – | 5 of 5 | – |

### One section at a time

27 runs with the automatic method: 15 proven optimal, median 9.33 s, slowest 10.06 s.

