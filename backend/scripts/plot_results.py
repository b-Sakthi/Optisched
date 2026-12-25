"""Draws docs/results/*.svg from the benchmark's CSV files. Needs matplotlib.

    python -m scripts.plot_results ../docs/results
"""

import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

NAMES = {"hybrid": "OptiSched hybrid", "annealing": "Simulated annealing", "cpsat": "CP-SAT (exact)",
         "genetic": "Genetic algorithm", "greedy": "Greedy"}
TITLES = {"small": "Small\n15 sections", "medium": "Medium\n27 sections",
          "large": "Large\n54 sections", "tight": "Tight\n27 sections, scarce rooms and hours"}
INK, OTHER, TEXT, GRID = "#1e3a8a", "#94a3b8", "#334155", "#e2e8f0"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "text.color": TEXT,
                     "axes.labelcolor": TEXT, "xtick.color": TEXT, "ytick.color": TEXT,
                     "svg.hashsalt": "optisched"})


def read(path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def clean(axis):
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.spines["bottom"].set_color(GRID)
    axis.tick_params(length=0)


def penalties(folder: Path) -> None:
    values = defaultdict(list)
    for r in read(folder / "runs.csv"):
        if r["method"] in NAMES:
            values[(r["instance"], r["method"])].append(
                float(r["penalty"]) if r["penalty"] else None
            )
    figure, axes = plt.subplots(1, 4, figsize=(11, 2.7), sharey=True)
    order = list(NAMES)[::-1]
    for axis, (instance, title) in zip(axes, TITLES.items()):
        for y, method in enumerate(order):
            legal = [v for v in values[(instance, method)] if v is not None]
            total = len(values[(instance, method)])
            if not legal:
                axis.text(0, y, " no conflict-free timetable", va="center")
                continue
            median = statistics.median(legal)
            axis.barh(y, median, height=0.55, color=INK if method == "hybrid" else OTHER)
            note = "" if len(legal) == total else f" ({len(legal)} of {total} runs)"
            axis.text(median, y, f" {median:,.0f}{note}", va="center",
                      fontweight="bold" if method == "hybrid" else "normal")
        axis.set_title(title, loc="left", fontsize=9.5, color=TEXT)
        axis.set_yticks(range(len(order)), [NAMES[m] for m in order])
        axis.set_xticks([])
        axis.set_xlim(0, axis.get_xlim()[1] * 1.45)
        clean(axis)
    figure.tight_layout(w_pad=1)
    figure.savefig(folder / "penalty.svg", metadata={"Date": None})


def convergence(folder: Path, instance: str = "large", limit: int = 30) -> None:
    runs = defaultdict(list)
    for h in read(folder / "history.csv"):
        if h["instance"] == instance and h["method"] in NAMES and h["violations"] == "0":
            runs[(h["method"], h["run"])].append((float(h["seconds"]), float(h["penalty"])))
    times = [t / 4 for t in range(1, limit * 4 + 1)]
    figure, axis = plt.subplots(figsize=(7.5, 3.6))
    ends = []
    for method, name in NAMES.items():
        curves = [points for (m, _), points in runs.items() if m == method]
        line = []
        for t in times:
            last = t == times[-1]  # a run may report its result just after the limit
            best = [min((p for s, p in points if last or s <= t), default=None) for points in curves]
            line.append(statistics.median(best) if best and None not in best else None)
        shown = [(t, v) for t, v in zip(times, line) if v is not None]
        if not shown:
            continue
        ours = method == "hybrid"
        axis.plot(*zip(*shown), color=INK if ours else OTHER, linewidth=2.6 if ours else 1.6,
                  zorder=3 if ours else 2)
        ends.append([shown[-1][1], name, ours])
    axis.set_ylim(0, 4500)
    ends.sort()
    at = -1e9
    for value, name, ours in ends:
        at = max(value, at + 230)
        axis.text(limit + 0.4, at, f"{name} {value:,.0f}", va="center",
                  color=INK if ours else TEXT, fontweight="bold" if ours else "normal")
    axis.set_xlim(0, limit)
    axis.set_xlabel("Seconds")
    axis.set_title("Penalty of the best conflict-free timetable, median of 5 universities "
                   "with 54 sections", loc="left", fontsize=9.5, color=TEXT)
    axis.grid(axis="y", color=GRID)
    axis.set_axisbelow(True)
    clean(axis)
    figure.tight_layout()
    figure.savefig(folder / "convergence.svg", metadata={"Date": None}, bbox_inches="tight")


if __name__ == "__main__":
    target = Path(sys.argv[1])
    penalties(target)
    convergence(target)
