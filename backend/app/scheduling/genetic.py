"""Baseline 3: genetic algorithm.

Direct encoding: a chromosome lists the time and room class of every session. Uses
tournament selection, uniform crossover per course, random mutation and elitism, which
is the textbook form most timetabling papers compare against. The population holds one
greedy timetable; the rest are random.
"""

from __future__ import annotations

import random
import time

from app.scheduling.constructive import construct
from app.scheduling.evaluate import HARD_WEIGHT, State
from app.scheduling.problem import Problem

POPULATION = 40
ELITE = 2
TOURNAMENT = 3
CROSSOVER = 0.9


def evolve(problem: Problem, seconds: float, seed: int = 0, on_progress=None):
    rng = random.Random(seed)
    started = time.perf_counter()
    n = len(problem.events)
    group_of = [problem.groups[e.group] for e in problem.events]
    scorer = State(problem)  # reused so the day-cost memo is shared by the population

    def random_gene(event):
        group = group_of[event]
        return (
            rng.choice(group.placements),
            tuple(rng.choice(part.room_classes) for part in group.parts),
        )

    def score(chromosome):
        current = scorer.assignment
        for event in range(n):
            if current[event] != chromosome[event]:
                if current[event] is not None:
                    scorer.remove(event)
                scorer.place(event, chromosome[event])
        return scorer.hard, scorer.soft

    def fitness(entry):
        return entry[0][0] * HARD_WEIGHT + entry[0][1]

    seedling = [
        value if value is not None else random_gene(e)
        for e, value in enumerate(construct(problem).assignment)
    ]
    population = [(score(seedling), seedling)]
    while len(population) < POPULATION and time.perf_counter() - started < seconds:
        chromosome = [random_gene(e) for e in range(n)]
        population.append((score(chromosome), chromosome))
    population.sort(key=fitness)
    best_key, best = population[0]
    history = [(time.perf_counter() - started, *best_key)]
    evaluations = len(population)
    mutation = 1.5 / max(n, 1)
    by_group: dict[int, list[int]] = {}
    for event in problem.events:
        by_group.setdefault(event.group, []).append(event.id)

    def pick():
        return min((rng.choice(population) for _ in range(TOURNAMENT)), key=fitness)[1]

    generation = 0
    while time.perf_counter() - started < seconds:
        generation += 1
        offspring = population[:ELITE]
        while len(offspring) < POPULATION:
            mother, father = pick(), pick()
            child = list(mother)
            if rng.random() < CROSSOVER:
                for events in by_group.values():
                    if rng.random() < 0.5:
                        for event in events:
                            child[event] = father[event]
            for event in range(n):
                if rng.random() < mutation:
                    child[event] = random_gene(event)
            offspring.append((score(child), child))
            evaluations += 1
            if time.perf_counter() - started >= seconds:
                break
        population = sorted(offspring, key=fitness)
        if population[0][0] < best_key:
            best_key, best = population[0]
            history.append((time.perf_counter() - started, *best_key))
        if on_progress and on_progress(time.perf_counter() - started, *best_key):
            break
    return best, evaluations, history
