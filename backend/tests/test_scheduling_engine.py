"""Module 2 and 4: every hard constraint on its own, combinations, and all algorithms."""

import random
import unittest
from collections import defaultdict

from tests.support import (
    WEEK, DatabaseTest, course, grid, minutes, room, section, teacher,
)

from app.models import Room
from app.schemas.timetable import TimetableGenerateRequest
from app.scheduling import SolveOptions, evaluate, solve
from app.scheduling import cpsat
from app.scheduling.evaluate import State
from app.services.importer import import_files, write_workbook
from app.services.problem_builder import build_problem
from app.services.timetable_service import check_schedule
from scripts.make_dataset import make

HOURLY = [(f"{h:02d}:00", f"{h:02d}:55") for h in range(9, 13)]
FULL_DAY = [(f"{h:02d}:00", f"{h:02d}:55") for h in range(8, 18)]


class HardConstraintTests(DatabaseTest):
    """Each test isolates one rule: tight enough that ignoring the rule would show."""

    def by_day(self, rows, key):
        days = defaultdict(list)
        for r in rows:
            days[(r[key], r["day"])].append(r)
        return days

    def assert_no_overlap(self, rows, key):
        for items in self.by_day(rows, key).values():
            items.sort(key=lambda r: r["start_time"])
            for a, b in zip(items, items[1:]):
                self.assertLessEqual(a["end_time"], b["start_time"])

    def test_faculty_section_and_room_are_never_double_booked(self):
        # 3 sections x 6 periods, one shared teacher and 2 rooms, on a 20-period week
        self.load(
            timings=grid(HOURLY), rooms=[room("R1"), room("R2")],
            sections=[section(n) for n in "PQR"], faculty=[teacher("F1", max_periods_per_day=None), teacher("F2")],
            requirements=[course(s, "SHARED", "F1", 4) for s in "PQR"] + [course(s, "OTHER", "F2", 2) for s in "PQR"],
        )
        rows = self.generate()["schedule"]
        self.assertEqual(len(rows), 18)
        for key in ("faculty_id", "class_id", "room_id"):
            self.assert_no_overlap(rows, key)

    def test_required_periods_are_all_scheduled(self):
        self.load(timings=grid(HOURLY), rooms=[room("R1")], sections=[section("A")],
                  faculty=[teacher("F1"), teacher("F2")],
                  requirements=[course("A", "X", "F1", 5), course("A", "Y", "F2", 3)])
        counts = defaultdict(int)
        for r in self.generate()["schedule"]:
            counts[r["subject_code"]] += 1
        self.assertEqual(dict(counts), {"X": 5, "Y": 3})

    def test_sixty_students_never_get_a_fifty_seat_room(self):
        self.load(timings=grid(HOURLY), rooms=[room("SMALL", 50), room("BIG", 60)],
                  sections=[section("A", students=60)], faculty=[teacher("F1")],
                  requirements=[course("A", "X", "F1", 5)])
        self.assertEqual({r["room_name"] for r in self.generate()["schedule"]}, {"BIG"})

    def test_labs_use_lab_rooms_in_consecutive_periods_without_spanning_lunch(self):
        times = [("10:00", "10:55"), ("11:00", "11:55"), ("13:00", "13:55"), ("14:00", "14:55")]
        self.load(timings=grid(times, WEEK[:2]), rooms=[room("R1"), room("LAB", 60, "lab")],
                  sections=[section("A")], faculty=[teacher("F1")],
                  requirements=[course("A", "L", "F1", 4, requires_lab="yes")])
        sessions = defaultdict(list)
        for r in self.generate()["schedule"]:
            self.assertEqual(r["room_name"], "LAB")
            sessions[r["session_key"]].append(r)
        self.assertEqual(sorted(len(s) for s in sessions.values()), [2, 2])
        for s in sessions.values():
            self.assertLessEqual(minutes(s[1]["start_time"]) - minutes(s[0]["end_time"]), 20)

    def test_travel_time_between_campuses(self):
        times = [("09:00", "09:55"), ("10:00", "10:55"), ("11:00", "11:55")]
        data = dict(
            rooms=[room("C1", campus="Central"), room("Q1", campus="Quasar")],
            sections=[section("A", campus="Central"), section("B", campus="Quasar")],
            faculty=[teacher("F1")], requirements=[course("A", "X", "F1", 1), course("B", "X", "F1", 1)])
        self.load(timings=grid(times, ["Monday"]), **data)
        rows = sorted(self.generate()["schedule"], key=lambda r: r["start_time"])
        self.assertGreaterEqual(minutes(rows[1]["start_time"]) - minutes(rows[0]["end_time"]), 30)

    def test_impossible_travel_is_explained(self):
        times = [("09:00", "09:55"), ("10:00", "10:55")]
        self.load(timings=grid(times, ["Monday"]),
                  rooms=[room("C1", campus="Central"), room("Q1", campus="Quasar")],
                  sections=[section("A", campus="Central"), section("B", campus="Quasar")],
                  faculty=[teacher("F1")], requirements=[course("A", "X", "F1", 1), course("B", "X", "F1", 1)])
        self.assert_impossible("INFEASIBLE", "travel time")
        self.rules(campus_travel_minutes=5)
        self.assertEqual(len(self.generate()["schedule"]), 2)

    def test_nobody_has_a_day_longer_than_eight_hours(self):
        # 10 one-hour periods from 08:00 to 17:55; both ends are attractive only if span is ignored
        self.load(timings=grid(FULL_DAY, WEEK[:2]), rooms=[room("R1"), room("R2")],
                  sections=[section("A"), section("B")], faculty=[teacher(f"F{i}") for i in range(1, 5)],
                  requirements=[course(s, f"S{i}", f"F{i}", 3) for s in "AB" for i in range(1, 5)])
        rows = self.generate()["schedule"]
        for key in ("class_id", "faculty_id"):
            for items in self.by_day(rows, key).values():
                span = max(minutes(r["end_time"]) for r in items) - min(minutes(r["start_time"]) for r in items)
                self.assertLessEqual(span, 480)

    def test_more_than_eight_hours_in_one_day_is_impossible(self):
        self.load(timings=grid(FULL_DAY, ["Monday"]), rooms=[room("R1")], sections=[section("A")],
                  faculty=[teacher(f"F{i}") for i in range(3)],
                  requirements=[course("A", f"S{i}", f"F{i}", 3) for i in range(3)])
        self.assert_impossible("INFEASIBLE", "maximum length of a working day")

    def test_no_more_than_three_hours_of_continuous_teaching(self):
        times = HOURLY + [("14:00", "14:55")]
        self.load(timings=grid(times, ["Monday"]), rooms=[room("R1")],
                  sections=[section(n) for n in "ABCD"], faculty=[teacher("F1")],
                  requirements=[course(s, "X", "F1", 1) for s in "ABCD"])
        starts = {r["start_time"] for r in self.generate()["schedule"]}
        self.assertNotEqual(starts, {"09:00", "10:00", "11:00", "12:00"})

    def test_four_continuous_hours_are_impossible(self):
        self.load(timings=grid(HOURLY, ["Monday"]), rooms=[room("R1")],
                  sections=[section(n) for n in "ABCD"], faculty=[teacher("F1")],
                  requirements=[course(s, "X", "F1", 1) for s in "ABCD"])
        self.assert_impossible("INFEASIBLE", "continuous teaching")

    def test_daily_and_weekly_faculty_limits(self):
        self.load(timings=grid(HOURLY), rooms=[room("R1"), room("R2")], sections=[section("A"), section("B")],
                  faculty=[teacher("F1", max_periods_per_day=2, max_periods_per_week=10)],
                  requirements=[course("A", "X", "F1", 5), course("B", "X", "F1", 5)])
        for items in self.by_day(self.generate()["schedule"], "faculty_id").values():
            self.assertLessEqual(len(items), 2)
        self.load(faculty=[teacher("F1", max_periods_per_day=2, max_periods_per_week=9)])
        self.assert_impossible("above their limit of 9")

    def test_unavailable_hours_are_respected(self):
        self.load(timings=grid(HOURLY[:2], WEEK[:2]), rooms=[room("R1")], sections=[section("A")],
                  faculty=[teacher("F1")], requirements=[course("A", "X", "F1", 2)],
                  availability=[{"faculty": "F1", "day": "Monday", "start_time": "09:00", "end_time": "13:00",
                                 "kind": "unavailable"}])
        self.assertEqual({r["day"] for r in self.generate()["schedule"]}, {"Tuesday"})
        self.load(availability=[{"faculty": "F1", "day": "Tuesday", "start_time": "09:30", "end_time": "10:30",
                                 "kind": "unavailable"}])
        self.assert_impossible("is free for only 0")

    def test_joint_class_shares_time_room_and_teacher_but_keeps_its_codes(self):
        self.load(timings=grid(HOURLY), rooms=[room("SMALL", 60), room("HALL", 120, "lecture_hall")],
                  sections=[section("CC", "Cloud", students=55), section("AM", "AI", students=50)],
                  faculty=[teacher("F1")],
                  requirements=[course("CC", "EVS306", "F1", 2, combined_group="EVS"),
                                course("AM", "EVS406", "F1", 2, combined_group="EVS")])
        rows = self.generate()["schedule"]
        slots = defaultdict(set)
        for r in rows:
            slots[r["class_name"]].add((r["day"], r["start_time"], r["room_name"], r["faculty_name"]))
        self.assertEqual(slots["Sec CC"], slots["Sec AM"])
        self.assertEqual({r["room_name"] for r in rows}, {"HALL"})  # 105 students together
        self.assertEqual({r["subject_code"] for r in rows}, {"EVS306", "EVS406"})

    def test_parallel_electives_run_together_in_different_rooms(self):
        self.load(timings=grid(HOURLY), rooms=[room("R1"), room("R2")], sections=[section("A"), section("B")],
                  faculty=[teacher("F1"), teacher("F2")],
                  requirements=[course(s, e, f, 3, elective_basket="OE", combined_group=f"OE-{e}", expected_students=25)
                                for s in "AB" for e, f in (("FIN", "F1"), ("PSY", "F2"))])
        slots, rooms = defaultdict(set), defaultdict(set)
        for r in self.generate()["schedule"]:
            slots[r["subject_code"]].add((r["day"], r["start_time"]))
            rooms[(r["day"], r["start_time"])].add(r["room_name"])
        self.assertEqual(slots["FIN"], slots["PSY"])
        self.assertTrue(all(len(names) == 2 for names in rooms.values()))

    def test_inconsistent_joint_class_is_rejected_with_advice(self):
        self.load(timings=grid(HOURLY), rooms=[room("R1", 200)], sections=[section("A"), section("B")],
                  faculty=[teacher("F1"), teacher("F2")],
                  requirements=[course("A", "X", "F1", 2, combined_group="J"),
                                course("B", "X", "F2", 2, combined_group="J")])
        self.assert_impossible("joint class 'J'", "same faculty member")

    def test_fully_packed_week_is_solved(self):
        """Edge case: every period of the only room is needed (100% use)."""
        self.rules(max_continuous_minutes=0)
        self.load(timings=grid(HOURLY, WEEK), rooms=[room("R1")], sections=[section("A"), section("B")],
                  faculty=[teacher("F1"), teacher("F2")],
                  requirements=[course("A", "X", "F1", 5), course("A", "Y", "F2", 5),
                                course("B", "X", "F1", 5), course("B", "Y", "F2", 5)])
        rows = self.generate()["schedule"]
        self.assertEqual(len({(r["day"], r["start_time"]) for r in rows}), 20)


class ValidatorTests(DatabaseTest):
    """The validator must catch every kind of damage without help from the solver."""

    def setUp(self):
        super().setUp()
        self.load(
            timings=grid(FULL_DAY), rooms=[room("C1", campus="Central"), room("C2", campus="Central"),
                                           room("Q1", campus="Quasar"), room("TINY", 10), room("LAB", 60, "lab")],
            sections=[section("A"), section("B", students=40)],
            faculty=[teacher("F1", max_periods_per_day=3), teacher("F2"), teacher("F3")],
            qualifications=[{"faculty": "F1", "subject": "X"}, {"faculty": "F2", "subject": "Y"}],
            requirements=[course("A", "X", "F1", 4), course("B", "X", "F1", 4),
                          course("A", "Y", "F2", 3), course("B", "Y", "F2", 3)],
            subjects=[{"code": "X", "name": "X"}, {"code": "Y", "name": "Y"}])
        self.good = self.generate()["schedule"]
        self.assertTrue(check_schedule(self.db, self.good)["is_valid"])

    def damaged(self, pick, **changes):
        rows = [dict(r) for r in self.good]
        next(r for r in rows if pick(r)).update(changes)
        return check_schedule(self.db, rows)

    def test_detects_each_violation(self):
        a, b = [r for r in self.good if r["class_name"] == "Sec A"][:2]
        time = {k: b[k] for k in ("day", "start_time", "end_time")}
        self.assertGreater(self.damaged(lambda r: r["session_key"] == a["session_key"], **time)["section_clashes"], 0)
        f1 = [r for r in self.good if r["faculty_name"] == "Faculty F1"]
        time = {k: f1[1][k] for k in ("day", "start_time", "end_time")}
        self.assertGreater(self.damaged(lambda r: r["session_key"] == f1[0]["session_key"], **time)["faculty_clashes"], 0)
        other = next(r for r in self.good if r["session_key"] != a["session_key"] and r["class_name"] == "Sec B")
        self.assertGreater(self.damaged(
            lambda r: r["session_key"] == a["session_key"], room_id=other["room_id"], day=other["day"],
            start_time=other["start_time"], end_time=other["end_time"])["room_clashes"], 0)
        rooms = {r.name: r.id for r in self.db.query(Room)}
        self.assertGreater(self.damaged(lambda r: r is not None and r["class_name"] == "Sec A", room_id=rooms["TINY"])["eligibility_violations"], 0)
        self.assertGreater(self.damaged(lambda r: r["class_name"] == "Sec A", room_id=rooms["LAB"], room_type="lab")["eligibility_violations"], 0)

    def test_detects_rule_violations(self):
        base = next(r for r in self.good if r["faculty_name"] == "Faculty F1")
        rooms = {r.name: r.id for r in self.db.query(Room)}

        def row(start, room_name="C1", **more):
            hour = int(start[:2])
            return {**base, "day": "Monday", "start_time": start, "end_time": f"{hour:02d}:55",
                    "room_id": rooms[room_name], "session_key": start, **more}

        def messages(*rows):
            return " ".join(check_schedule(self.db, list(rows))["details"]["rule_violations"])

        self.assertIn("without a break", messages(*(row(f"{h:02d}:00") for h in (8, 9, 10, 11))))
        self.assertIn("the limit is 3", messages(*(row(f"{h:02d}:00") for h in (8, 9, 12, 13))))
        self.assertIn("day of 9.9 hours", messages(row("08:00"), row("17:00")))
        self.assertIn("minutes to go from Central", messages(row("08:00", "C1"), row("09:00", "Q1")))
        self.assertEqual("", messages(row("08:00", "C1"), row("10:00", "Q1")))

    def test_reports_missing_periods(self):
        self.assertTrue(check_schedule(self.db, self.good[1:])["curriculum_gaps"])


class AlgorithmTests(DatabaseTest):
    """All algorithms solve the same realistic two-campus instance under the same rules."""

    def setUp(self):
        super().setUp()
        import_files(self.db, [("d.xlsx", write_workbook(make("small")))], commit=True)
        self.built = build_problem(self.db, TimetableGenerateRequest(scope="university"))
        self.problem = self.built.problem

    def test_every_algorithm_is_scored_by_the_same_evaluator(self):
        for algorithm in ("greedy", "annealing", "genetic", "cpsat", "hybrid"):
            with self.subTest(algorithm):
                solution = solve(self.problem, SolveOptions(algorithm, 4, seed=3))
                score = evaluate(self.problem, solution.assignment)
                self.assertEqual(score["hard_violations"], 0)
                self.assertEqual(solution.history[-1][1:], (0, score["soft_penalty"]))

    def test_hybrid_improves_on_the_greedy_baseline(self):
        greedy = evaluate(self.problem, solve(self.problem, SolveOptions("greedy")).assignment)
        hybrid = evaluate(self.problem, solve(self.problem, SolveOptions("hybrid", 5)).assignment)
        self.assertLess(hybrid["soft_penalty"], 0.7 * greedy["soft_penalty"])

    def test_exact_model_and_evaluator_agree(self):
        """Fix a timetable inside the CP-SAT model: its objective must equal our score."""
        for seed in (1, 2, 3):
            assignment = solve(self.problem, SolveOptions("annealing", 1, seed)).assignment
            model = cpsat.Model(self.problem)
            chosen = {(self.problem.events[e].group, v[0]) for e, v in enumerate(assignment)}
            rooms = {(self.problem.events[e].group, i, v[0], c)
                     for e, v in enumerate(assignment) for i, c in enumerate(v[1])}
            for key, x in model.x.items():
                model.m.Add(x == (key in chosen))
            for key, z in model.z.items():
                model.m.Add(z == (key in rooms))
            solver = cpsat.make_solver(10)
            self.assertEqual(solver.StatusName(solver.Solve(model.m)), "OPTIMAL")
            score = evaluate(self.problem, assignment)
            self.assertEqual(score["hard_violations"], 0)
            self.assertEqual(score["soft_penalty"], round(solver.ObjectiveValue()))

    def test_incremental_scoring_matches_full_scoring(self):
        rng = random.Random(1)
        state = State(self.problem, solve(self.problem, SolveOptions("greedy")).assignment)
        for step in range(600):
            event = rng.randrange(len(self.problem.events))
            group = state.group_of[event]
            if state.assignment[event] is not None:
                state.remove(event)
            if rng.random() < 0.95:
                state.place(event, (rng.choice(group.placements),
                                    tuple(rng.choice(p.room_classes) for p in group.parts)))
            if step % 100 == 0:
                full = evaluate(self.problem, state.assignment)
                self.assertEqual((state.hard, state.soft), (full["hard_violations"], full["soft_penalty"]))

    def test_manual_edit_score_matches_solver_score(self):
        for algorithm in ("greedy", "annealing", "hybrid"):  # greedy uses many late periods
            result = self.generate(seconds=2, algorithm=algorithm)
            response = self.client.post(
                "/api/timetable/check", json={"schedule": result["schedule"]}
            ).json()
            self.assertTrue(response["validation"]["is_valid"])
            self.assertEqual(response["quality"]["soft"], result["quality"]["soft"])
            self.assertEqual(response["quality"]["soft_penalty"], result["quality"]["soft_penalty"])


if __name__ == "__main__":
    unittest.main()
