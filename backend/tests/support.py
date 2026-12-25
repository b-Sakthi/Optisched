"""Shared helpers: an isolated database and tiny datasets written as plain dictionaries."""

import os

os.environ["TESTING"] = "1"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ.setdefault("CLERK_SECRET_KEY", "sk_test_mock_test_key_for_testing")

import unittest

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.auth import get_current_user
from app.db.session import Base, SessionLocal, engine
from app.main import app
from app.schemas.timetable import TimetableGenerateRequest
from app.scheduling.problem import Rules
from app.services.importer import import_files, write_workbook
from app.services.rules import save_rules
from app.services.timetable_service import generate

WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def grid(times, days=WEEK):
    """[("08:00", "08:55"), ...] -> rows for the Timings sheet."""
    return [
        {"day": day, "period": f"Period {i}", "start_time": s, "end_time": e, "is_break": "no"}
        for day in days for i, (s, e) in enumerate(times, start=1)
    ]


def section(name, department="CSE", semester=5, students=50, campus=None):
    return {"name": f"Sec {name}", "department": department, "semester": semester,
            "student_count": students, "campus": campus}


def teacher(code, **limits):
    return {"employee_id": code, "name": f"Faculty {code}", "email": f"{code.lower()}@example.edu",
            "department": "CSE", **limits}


def room(name, capacity=60, kind="classroom", campus=None):
    return {"name": name, "capacity": capacity, "room_type": kind, "campus": campus}


def course(section_name, subject, faculty, periods, **more):
    return {"section": f"Sec {section_name}", "subject": subject, "faculty": faculty,
            "weekly_periods": periods, **more}


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides.clear()
        Base.metadata.create_all(bind=engine)
        self.db = SessionLocal()
        self.client = TestClient(app)
        self.sign_in("admin")

    def tearDown(self):
        self.db.close()
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)

    def sign_in(self, role, **more):
        app.dependency_overrides[get_current_user] = lambda: {
            "user_id": f"{role}_1", "session_id": "s", "role": role, "payload": {}, **more}

    def load(self, **sheets):
        subjects = sheets.setdefault("subjects", [])
        known = {s["code"] for s in subjects}
        for r in sheets.get("requirements", []):
            if r["subject"] not in known:
                known.add(r["subject"])
                subjects.append({"code": r["subject"], "name": f"Subject {r['subject']}", "department": "CSE"})
        result = import_files(self.db, [("data.xlsx", write_workbook(sheets))], commit=True)
        problems = [e for s in result["sheets"] for e in s["errors"]]
        self.assertEqual(problems, [])
        return result

    def rules(self, **changes):
        return save_rules(self.db, Rules(**changes), "test")

    def generate(self, scope="university", seconds=5, **more):
        return generate(self.db, TimetableGenerateRequest(scope=scope, max_time_seconds=seconds, **more))

    def assert_impossible(self, *words, status=(400, 409), **request):
        with self.assertRaises(HTTPException) as caught:
            self.generate(**request)
        self.assertIn(caught.exception.status_code, status)
        for word in words:
            self.assertIn(word, caught.exception.detail)


def minutes(clock):
    hours, mins = clock.split(":")
    return int(hours) * 60 + int(mins)
