"""Module 3 and 4: import, jobs, manual changes, publishing, reports, downloads, sign-in."""

import io
import os
import time
import unittest
from datetime import date, timedelta
from unittest import mock

from openpyxl import load_workbook

from tests.support import WEEK, DatabaseTest, course, grid, room, section, teacher

from app.api.session import _failures
from app.core.auth import get_current_user
from app.core.security import hash_password
from app.main import app
from app.models import (
    ClassSection, CourseOffering, PublishedTimetable, Room, TimetableConfig, User,
)
from app.services import reports
from app.services.importer import write_workbook

HOURS = [(f"{h:02d}:00", f"{h:02d}:55") for h in (9, 10, 11, 12, 14, 15)]


class Small(DatabaseTest):
    """Two CSE sections and one CC section sharing a teacher and a joint class."""

    def load_small(self):
        self.load(
            timings=grid(HOURS),
            rooms=[room("LT201"), room("LT202"), room("HALL", 150, "lecture_hall"), room("LAB1", 60, "lab")],
            sections=[section("A"), section("B"), section("C", "CC")],
            faculty=[teacher(f"F{i}") for i in range(1, 5)],
            requirements=[
                *(course(s, "OS", "F1", 3) for s in "AB"), *(course(s, "CN", "F2", 3) for s in "ABC"),
                *(course(s, "LAB", "F3", 2, requires_lab="yes") for s in "ABC"),
                course("A", "EVS306", "F4", 2, combined_group="EVS"),
                course("C", "EVS406", "F4", 2, combined_group="EVS"),
            ],
        )
        self.id_of = {s.name: s.id for s in self.db.query(ClassSection)}

    def make(self, **body):
        response = self.client.post("/api/timetable/generate", json={"max_time_seconds": 3, **body})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def publish(self, result, title="T", expect=201):
        response = self.client.post("/api/timetable/publish", json={
            "title": title, "scope": result["scope"], "class_id": result["class_id"],
            "department": result["department"], "semester": result["semester"],
            "schedule": result["schedule"]})
        self.assertEqual(response.status_code, expect, response.text)
        return response.json()


class ImportTests(DatabaseTest):
    def upload(self, files, commit=False):
        return self.client.post(f"/api/import/workbook?commit={str(commit).lower()}", files=[
            ("files", (name, content, "application/octet-stream")) for name, content in files])

    def test_college_style_headers_are_understood(self):
        book = (
            b"Class List 2026,,,\nBranch,Sem,Section,Strength\nCSE,5,A,62\nCSE,5,B,58\n",
            b"Course Code,Course Title,Type\nCS501,Operating Systems,Theory\nCS502L,Networks Lab,Practical\n",
            b"Emp ID,Faculty Name,Official Email\nE1,Person One,one@example.edu\nE2,Person Two,\n",
            b"Room No,Seating Capacity,Category,Block\nLT202,70,Class Room,A\nLab 3,70,Computer Lab,B\n",
            b"Dept,Sem,Section,Course Code,Teacher,Hours per week\nCSE,5,A,CS501,Person One,4\n"
            b"CSE,5,B,CS501,E1,4\nCSE,5,A,CS502L,E2,2\n",
        )
        names = ("classes.csv", "courses.csv", "staff.csv", "rooms.csv", "allocation.csv")
        response = self.upload(list(zip(names, book)), commit=True)
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["error_count"], 0, data)
        self.assertTrue(data["committed"])
        self.assertEqual({s.name for s in self.db.query(ClassSection)}, {"CSE-5A", "CSE-5B"})
        self.assertEqual({(r.name, r.room_type) for r in self.db.query(Room)}, {("LT202", "classroom"), ("Lab 3", "lab")})
        self.assertEqual(sorted((o.weekly_periods, o.requires_lab) for o in self.db.query(CourseOffering)),
                         [(2, True), (4, False), (4, False)])

    def test_errors_name_the_row_and_nothing_is_saved(self):
        data = {"sections": [{"name": "CSE-5A", "department": "CSE", "semester": 9},
                             {"name": "CSE-5B", "department": "CSE", "semester": 5}],
                "requirements": [{"section": "CSE-5B", "subject": "NOPE", "faculty": "F9", "weekly_periods": "many"}]}
        result = self.upload([("d.xlsx", write_workbook(data))], commit=True).json()
        self.assertFalse(result["committed"])
        rows = {s["key"]: s["errors"] for s in result["sheets"] if s["errors"]}
        self.assertEqual(rows["sections"][0]["row"], 2)
        self.assertIn("1 to 8", rows["sections"][0]["errors"][0])
        self.assertEqual(len(rows["requirements"][0]["errors"]), 3)
        self.assertEqual(self.db.query(ClassSection).count(), 0)

    def test_importing_again_updates_instead_of_duplicating(self):
        first = {"rooms": [{"name": "LT202", "capacity": 50}]}
        self.upload([("d.xlsx", write_workbook(first))], commit=True)
        same = self.upload([("d.xlsx", write_workbook(first))]).json()
        self.assertEqual((same["created"], same["updated"], same["can_import"]), (0, 0, False))
        changed = {"rooms": [{"name": "LT202", "capacity": 60}]}
        result = self.upload([("d.xlsx", write_workbook(changed))], commit=True).json()
        self.assertEqual((result["created"], result["updated"]), (0, 1))
        self.assertEqual([r.capacity for r in self.db.query(Room)], [60])

    def test_timings_become_the_saved_grid(self):
        self.load(sections=[section("A")], timings=grid(HOURS) + [
            {"day": d, "period": "Lunch", "start_time": "13:00", "end_time": "14:00", "is_break": "yes"} for d in WEEK])
        config = self.db.query(TimetableConfig).one()
        self.assertEqual((config.semester, len(config.days), len(config.days[0]["slots"])), (5, 5, 6))
        self.assertEqual(config.lunch_break["name"], "Lunch")

    def test_unusable_files_get_a_clear_answer(self):
        for name, content, words in (("photo.png", b"x", "not supported"), ("old.xls", b"x", "Save it as .xlsx"),
                                     ("bad.xlsx", b"x", "could not be opened"), ("a.csv", b"foo,bar\n1,2\n", "No timetable data")):
            response = self.upload([(name, content)])
            self.assertEqual(response.status_code, 400)
            self.assertIn(words, response.json()["detail"])

    def test_template_imports_cleanly_and_demo_dataset_loads(self):
        template = self.client.get("/api/import/template.xlsx")
        self.assertEqual(template.status_code, 200)
        self.assertEqual(self.upload([("t.xlsx", template.content)]).json()["error_count"], 0)
        demo = self.client.post("/api/academic-data/load-demo-data").json()
        self.assertEqual(demo["imported"]["sections"], 27)
        again = self.client.post("/api/academic-data/load-demo-data")
        self.assertEqual(again.status_code, 409)  # never mixes with existing records

    def test_clearing_needs_the_exact_phrase(self):
        self.client.post("/api/academic-data/load-demo-data")
        self.assertEqual(self.client.post("/api/academic-data/clear", json={"confirm": "yes"}).status_code, 400)
        self.assertEqual(self.client.post("/api/academic-data/clear", json={"confirm": "DELETE ALL"}).status_code, 200)
        self.assertEqual(self.db.query(ClassSection).count(), 0)

    def test_only_administrators_import(self):
        self.sign_in("faculty")
        self.assertEqual(self.upload([("d.csv", b"a,b")]).status_code, 403)


class JobTests(Small):
    def wait(self, job):
        for _ in range(200):
            view = self.client.get(f"/api/timetable/jobs/{job['id']}").json()
            if view["status"] in ("done", "failed"):
                return view
            time.sleep(0.1)
        self.fail("job did not finish")

    def test_generation_job_saves_a_draft(self):
        self.load_small()
        job = self.client.post("/api/timetable/jobs", json={"scope": "university", "max_time_seconds": 2, "algorithm": "hybrid"})
        self.assertEqual(job.status_code, 202)
        view = self.wait(job.json())
        self.assertEqual(view["status"], "done", view["error"])
        self.assertEqual(view["hard_violations"], 0)
        drafts = self.client.get("/api/timetable/drafts").json()
        self.assertEqual(drafts[0]["id"], view["result"]["draft_id"])
        self.assertEqual(drafts[0]["title"], "Whole university")

    def test_stopping_keeps_the_best_timetable_so_far(self):
        self.load_small()
        job = self.client.post("/api/timetable/jobs", json={"scope": "university", "max_time_seconds": 60, "algorithm": "hybrid"}).json()
        time.sleep(1.5)
        started = time.time()
        self.client.post(f"/api/timetable/jobs/{job['id']}/stop")
        view = self.wait(job)
        self.assertLess(time.time() - started, 10)
        self.assertEqual(view["status"], "done")
        self.assertTrue(view["result"]["validation"]["is_valid"])

    def test_comparison_reports_every_run(self):
        self.load_small()
        job = self.client.post("/api/timetable/compare", json={
            "scope": "university", "max_time_seconds": 1, "algorithms": ["greedy", "annealing", "hybrid"], "runs": 2}).json()
        runs = self.wait(job)["result"]["runs"]
        self.assertEqual([r["algorithm"] for r in runs], ["greedy", "annealing", "annealing", "hybrid", "hybrid"])

    def test_bad_data_is_reported_immediately(self):
        response = self.client.post("/api/timetable/jobs", json={"scope": "university"})
        self.assertEqual(response.status_code, 404)


class PublishingTests(Small):
    def test_other_departments_published_classes_are_never_double_booked(self):
        self.load_small()
        self.publish(self.make(scope="department", department="CSE"))
        # F2 teaches both departments; C is generated afterwards and must fit around CSE
        cc = self.make(scope="class", class_id=self.id_of["Sec C"])
        self.publish(cc)
        live = self.client.get("/api/timetable/live").json()["schedule"]
        busy = [(r["faculty_id"], r["day"], r["start_time"]) for r in reports.physical_classes(live)]
        self.assertEqual(len(busy), len(set(busy)))
        self.assertEqual({r["class_name"] for r in live}, {"Sec A", "Sec B", "Sec C"})

    def test_joint_class_joins_the_time_already_published(self):
        self.load_small()
        everything = self.make(scope="university")
        self.publish(everything)
        again = self.make(scope="class", class_id=self.id_of["Sec C"])
        def evs(rows, code):
            return {(r["day"], r["start_time"], r["room_name"]) for r in rows if r["subject_code"] == code}
        self.assertEqual(evs(again["schedule"], "EVS406"), evs(everything["schedule"], "EVS306"))

    def test_joint_partner_is_added_when_nothing_is_published(self):
        self.load_small()
        result = self.make(scope="class", class_id=self.id_of["Sec C"])
        self.assertEqual({r["class_name"] for r in result["schedule"]}, {"Sec A", "Sec C"})
        self.assertTrue(any("Added Sec A" in n for n in result["notes"]))

    def test_republishing_one_section_leaves_the_others_in_force(self):
        self.load_small()
        first = self.publish(self.make(scope="department", department="CSE"), "CSE")
        self.publish(self.make(scope="class", class_id=self.id_of["Sec B"], seed=5), "Only B")
        latest = lambda s: self.client.get(f"/api/timetable/published/latest?class_id={self.id_of[s]}").json()
        self.assertEqual(latest("Sec B")["title"], "Only B")
        self.assertEqual(latest("Sec A")["title"], "CSE")
        self.assertEqual({r["class_name"] for r in latest("Sec A")["schedule"]}, {"Sec A"})
        # restoring the older version puts B back
        restored = self.client.post(f"/api/timetable/published/{first['id']}/restore")
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(latest("Sec B")["title"], "CSE")
        self.assertEqual(self.db.query(PublishedTimetable).filter_by(is_active=True).count(), 1)

    def test_publishing_with_an_earlier_start_date_counts_earlier_classes(self):
        self.load_small()
        result = self.make(scope="university")
        start = date.today() - timedelta(days=28)
        body = {"title": "T", "scope": "university", "schedule": result["schedule"],
                "effective_from": start.isoformat()}
        self.assertEqual(self.client.post("/api/timetable/publish", json=body).status_code, 201)
        room = result["schedule"][0]["room_id"]
        history = self.client.get(
            f"/api/reports/room-history?room_id={room}&start={start.isoformat()}"
        ).json()
        weekly = {(r["day"], r["start_time"]) for r in result["schedule"] if r["room_id"] == room}
        self.assertGreaterEqual(history["classes_held"], 4 * len(weekly))

    def test_published_timetable_can_be_corrected_through_a_copy(self):
        self.load_small()
        self.publish(self.make(scope="university"))
        copy = self.client.post("/api/timetable/drafts/from-live").json()
        self.assertTrue(copy["validation"]["is_valid"])
        self.publish(copy, "Corrected")
        self.assertEqual(self.client.get("/api/timetable/live").json()["title"], "Corrected")
        self.assertEqual(self.db.query(PublishedTimetable).filter_by(is_active=True).count(), 1)

    def test_a_clash_with_another_section_blocks_publishing(self):
        self.load_small()
        self.publish(self.make(scope="department", department="CSE"))
        taken = self.client.get("/api/timetable/live").json()["schedule"]
        cc = self.make(scope="class", class_id=self.id_of["Sec C"])
        mine = next(r for r in cc["schedule"] if r["subject_code"] == "CN")
        other = next(r for r in taken if r["subject_code"] == "CN" and r["class_name"] != "Sec C")
        mine.update({k: other[k] for k in ("day", "start_time", "end_time")})
        self.assertIn("faculty clash", self.publish(cc, expect=400)["detail"])

    def test_records_in_a_published_timetable_cannot_be_deleted(self):
        self.load_small()
        self.publish(self.make(scope="university"))
        room_id = self.db.query(Room).filter_by(name="LAB1").one().id
        response = self.client.delete(f"/api/rooms/{room_id}")
        self.assertEqual(response.status_code, 409)
        self.assertIn("inactive", response.json()["detail"])


class EditingTests(Small):
    def setUp(self):
        super().setUp()
        self.load_small()
        self.rows = self.make(scope="university")["schedule"]

    def options(self, row, rows=None):
        response = self.client.post("/api/timetable/move-options", json={
            "schedule": rows or self.rows, "session_key": row["session_key"]})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_allowed_moves_stay_valid_and_blocked_moves_say_why(self):
        for code in ("OS", "LAB", "EVS306"):
            row = next(r for r in self.rows if r["subject_code"] == code)
            choices = self.options(row)["options"]
            self.assertTrue(any(o["is_current"] for o in choices))
            allowed = [o for o in choices if o["allowed"] and not o["is_current"]]
            self.assertTrue(allowed)
            for blocked in (o for o in choices if not o["allowed"]):
                self.assertTrue(blocked["reasons"])
            for option in allowed[:4]:
                moved = self.client.post("/api/timetable/move", json={
                    "schedule": self.rows, "session_key": row["session_key"],
                    "day": option["day"], "start_time": option["start_time"]}).json()
                self.assertTrue(moved["validation"]["is_valid"], moved["validation"]["details"])
                self.assertEqual(moved["validation"]["curriculum_gaps"], [])
                self.assertEqual(len(moved["schedule"]), len(self.rows))

    def test_a_joint_class_moves_for_all_its_sections(self):
        row = next(r for r in self.rows if r["subject_code"] == "EVS306")
        option = next(o for o in self.options(row)["options"] if o["allowed"] and not o["is_current"])
        rows = self.client.post("/api/timetable/move", json={
            "schedule": self.rows, "session_key": row["session_key"], "day": option["day"],
            "start_time": option["start_time"]}).json()["schedule"]
        times = lambda code: {(r["day"], r["start_time"], r["room_id"]) for r in rows if r["subject_code"] == code}
        self.assertEqual(times("EVS306"), times("EVS406"))
        self.assertIn((option["day"], option["start_time"]), {t[:2] for t in times("EVS306")})

    def test_changing_only_the_room(self):
        row = next(r for r in self.rows if r["subject_code"] == "OS")
        other = next(r for r in self.options(row)["rooms"] if not r["is_current"])
        moved = self.client.post("/api/timetable/move", json={
            "schedule": self.rows, "session_key": row["session_key"], "day": row["day"],
            "start_time": row["start_time"], "room_id": other["id"]}).json()
        self.assertTrue(moved["validation"]["is_valid"])
        self.assertTrue(any(r["room_id"] == other["id"] and r["subject_code"] == "OS" for r in moved["schedule"]))

    def test_draft_can_be_edited_and_deleted(self):
        job = self.client.post("/api/timetable/jobs", json={"scope": "university", "max_time_seconds": 1}).json()
        while (view := self.client.get(f"/api/timetable/jobs/{job['id']}").json())["status"] in ("queued", "running"):
            time.sleep(0.1)
        draft = view["result"]["draft_id"]
        saved = self.client.put(f"/api/timetable/drafts/{draft}", json={"title": "Plan B", "schedule": self.rows}).json()
        self.assertEqual((saved["title"], saved["edited"]), ("Plan B", True))
        self.assertEqual(self.client.delete(f"/api/timetable/drafts/{draft}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/timetable/drafts/{draft}").status_code, 404)


class ReportTests(Small):
    def setUp(self):
        super().setUp()
        self.load_small()
        self.published = self.publish(self.make(scope="university"))
        self.live = self.client.get("/api/timetable/live").json()["schedule"]

    def test_room_history_counts_real_dates_holidays_and_versions(self):
        """'How many classes happened in LT202 this semester?'"""
        monday = date(2026, 8, 3)
        self.client.post("/api/terms", json={
            "name": "Odd semester 2026", "start_date": "2026-08-03", "end_date": "2026-12-18",
            "holidays": ["2026-08-10"], "is_current": True})
        timetable = self.db.get(PublishedTimetable, self.published["id"])
        timetable.effective_from = monday
        self.db.commit()
        used = next(r["room_id"] for r in self.live if r["day"] == "Monday")
        weekly = [r for r in reports.physical_classes(self.live) if r["room_id"] == used]
        on_monday = sum(r["day"] == "Monday" for r in weekly)
        url = f"/api/reports/room-history?room_id={used}&start=2026-08-03&end=2026-08-14"
        data = self.client.get(url).json()
        self.assertEqual(data["classes_held"], 2 * len(weekly) - on_monday)  # 10 August was a holiday
        self.assertEqual(sum(c["periods"] for c in data["by_class"]), data["classes_held"])
        self.assertEqual(self.client.get(url + "&semester=1").json()["classes_held"], 0)
        # the version ends after the first week
        timetable.effective_to = monday + timedelta(days=6)
        self.db.commit()
        self.assertEqual(self.client.get(url).json()["classes_held"], len(weekly))
        sheet = load_workbook(io.BytesIO(self.client.get(url + "&format=xlsx").content)).active
        self.assertEqual(sheet["F1"].value, "Classes held")

    def test_who_is_free_now(self):
        row = next(r for r in self.live if r["faculty_name"] == "Faculty F1")
        url = f"/api/reports/free-faculty?day={row['day']}&time={row['start_time']}&minutes=30"
        data = self.client.get(url).json()
        self.assertIn("Faculty F1", [p["name"] for p in data["busy"]])
        self.assertEqual(len(data["free"]) + len(data["busy"]), 4)
        for person in data["free"]:
            self.assertFalse(any(r["faculty_name"] == person["name"] and r["day"] == row["day"]
                                 and r["start_time"] == row["start_time"] for r in self.live))
        csv = self.client.get(url + "&format=csv")
        self.assertIn("attachment", csv.headers["content-disposition"])
        self.assertIn("Employee ID", csv.text)

    def test_free_rooms_and_meeting_times(self):
        row = self.live[0]
        rooms = self.client.get(f"/api/reports/free-rooms?day={row['day']}&time={row['start_time']}&minutes=30").json()["rooms"]
        self.assertNotIn(row["room_name"], [r["name"] for r in rooms])
        ids = [r["faculty_id"] for r in self.live]
        best = self.client.post("/api/reports/meeting-slots", json={"faculty_ids": list(set(ids)), "minutes": 60}).json()["options"][0]
        self.assertEqual(best["free"], best["total"])
        self.assertEqual(best["missing"], [])

    def test_utilisation_and_workload(self):
        rooms = {r["name"]: r for r in self.client.get("/api/reports/room-utilisation").json()["rooms"]}
        self.assertEqual(rooms["LAB1"]["periods_per_week"], 6)
        self.assertEqual(rooms["LAB1"]["percent"], 20.0)  # 6 of 30 periods
        load = {r["name"]: r["periods_per_week"] for r in self.client.get("/api/reports/faculty-workload").json()}
        self.assertEqual(load, {"Faculty F1": 6, "Faculty F2": 9, "Faculty F3": 6, "Faculty F4": 2})

    def test_students_see_no_staff_details(self):
        self.sign_in("student")
        for path in ("faculty", "faculty-availability", "faculty-subjects", "course-offerings",
                     "academic-data/overview"):
            self.assertEqual(self.client.get(f"/api/{path}").status_code, 403, path)
        self.assertEqual(self.client.get("/api/sections").status_code, 200)

    def test_students_cannot_open_reports(self):
        self.sign_in("student")
        self.assertEqual(self.client.get("/api/reports/free-faculty").status_code, 403)
        self.assertEqual(self.client.get(f"/api/timetable/live?class_id={self.id_of['Sec A']}").status_code, 200)

    def test_excel_and_calendar_downloads(self):
        book = load_workbook(io.BytesIO(self.client.get("/api/timetable/live.xlsx").content))
        self.assertIn("Sec A", book.sheetnames)
        self.assertIn("LAB1", book.sheetnames)
        self.assertEqual(book["All classes"].max_row, len(self.live) + 1)
        ics = self.client.get(f"/api/timetable/live.ics?class_id={self.id_of['Sec A']}").text
        self.assertEqual(ics.count("BEGIN:VEVENT"), sum(r["class_name"] == "Sec A" for r in self.live))
        self.assertTrue(all(len(line.encode()) <= 75 for line in ics.split("\r\n")))

    def test_spreadsheet_formulas_in_names_are_neutralised(self):
        rows = [{**self.live[0], "subject_name": "=HYPERLINK(\"http://x\")"}]
        content = self.client.post("/api/timetable/export.xlsx", json={"schedule": rows}).content
        value = load_workbook(io.BytesIO(content))["All classes"]["I2"].value
        self.assertTrue(value.startswith("'="))


class LocalSignInTests(DatabaseTest):
    def setUp(self):
        super().setUp()
        app.dependency_overrides.pop(get_current_user)
        _failures.clear()
        self.mode = mock.patch.dict(os.environ, {"AUTH_MODE": "local", "AUTH_SECRET": "x" * 40})
        self.mode.start()
        self.user = User(email="reg@example.edu", password_hash=hash_password("Correct#123"), role="admin", name="Registrar")
        self.db.add(self.user)
        self.db.commit()

    def tearDown(self):
        self.mode.stop()
        super().tearDown()

    def login(self, password="Correct#123"):
        return self.client.post("/api/auth/login", json={"email": "reg@example.edu", "password": password})

    def test_sign_in_and_role(self):
        token = self.login().json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).json()["role"], "admin")
        self.assertEqual(self.client.get("/api/users", headers=headers).status_code, 200)
        # role changes and disabled accounts take effect at once
        self.user.role = "student"
        self.db.commit()
        self.assertEqual(self.client.get("/api/users", headers=headers).status_code, 403)
        self.user.is_active = False
        self.db.commit()
        self.assertEqual(self.client.get("/api/sections", headers=headers).status_code, 401)

    def test_forged_and_unsigned_tokens_are_rejected(self):
        import jwt
        claims = {"iss": "optisched", "sub": self.user.id, "exp": time.time() + 999}
        for token in (jwt.encode(claims, "y" * 40, algorithm="HS256"), jwt.encode(claims, None, algorithm="none"), "junk"):
            response = self.client.get("/api/sections", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(response.status_code, 401)

    def test_repeated_failures_are_slowed_down(self):
        codes = [self.login("Wrong#1234").status_code for _ in range(9)]
        self.assertEqual(codes, [401] * 8 + [429])

    def test_no_token_is_issued_in_clerk_mode(self):
        with mock.patch.dict(os.environ, {"AUTH_MODE": "clerk"}):
            self.assertNotIn("access_token", self.login().json())


class MigrationTests(unittest.TestCase):
    def test_an_older_database_is_extended_without_losing_data(self):
        from sqlalchemy import create_engine, inspect, text
        from app.db.migrate import upgrade
        engine = create_engine("sqlite://")
        with engine.begin() as c:
            c.execute(text("CREATE TABLE rooms (id INTEGER PRIMARY KEY, name VARCHAR(50) NOT NULL, room_type VARCHAR(20) "
                           "NOT NULL, capacity INTEGER NOT NULL, building VARCHAR(100), is_active BOOLEAN NOT NULL)"))
            c.execute(text("INSERT INTO rooms VALUES (1, 'LT202', 'classroom', 60, 'A', 1)"))
        self.assertIn("add rooms.campus", upgrade(engine, dry_run=True))
        self.assertNotIn("campus", {c["name"] for c in inspect(engine).get_columns("rooms")})
        upgrade(engine)
        with engine.connect() as c:
            self.assertEqual(c.execute(text("SELECT name, campus FROM rooms")).one(), ("LT202", None))
        self.assertEqual(upgrade(engine), [])


if __name__ == "__main__":
    unittest.main()
