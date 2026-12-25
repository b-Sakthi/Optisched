"""Import a whole college dataset from Excel or CSV in one step.

The files do not have to follow a fixed template. Sheets are recognised by name or by
their columns, and common column names are understood ("Dept", "Branch" and "Programme" all
mean department). Nothing is saved while any row has an error; every error names the
sheet, the row and what to do. Importing the same file again updates existing records.
"""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import Session

from app.models import (
    ClassSection,
    CourseOffering,
    Faculty,
    FacultyAvailability,
    FacultySubject,
    Room,
    Subject,
    TimetableConfig,
)
from app.schemas.timetable import VALID_DAYS

MAX_ROWS = 20_000


@dataclass
class Column:
    name: str
    title: str
    required: bool = False
    help: str = ""
    aliases: tuple[str, ...] = ()
    example: object = ""


@dataclass
class Sheet:
    key: str
    title: str
    purpose: str
    columns: list[Column]
    aliases: tuple[str, ...] = ()


C = Column
SHEETS: list[Sheet] = [
    Sheet("sections", "Sections", "One row per class section.", [
        C("name", "Section", True, "Unique within a department and semester",
          ("class", "class_name", "section_name", "class_section", "batch"), "CSE-5A"),
        C("code", "Class code", False, "Only if your files also use a short class code", ("class_id", "class_code"), ""),
        C("department", "Department", True, "", ("dept", "branch", "programme", "program", "course"), "CSE"),
        C("semester", "Semester", True, "1 to 8", ("sem", "semester_no"), 5),
        C("academic_year", "Year", False, "1 to 4. Worked out from the semester if empty",
          ("year", "year_of_study"), 3),
        C("student_count", "Students", False, "Used to choose a big enough room",
          ("strength", "class_strength", "no_of_students", "total_students", "size"), 60),
        C("campus", "Home campus", False, "Leave empty if you have one campus", ("campus", "location"), "Central Campus"),
    ], ("classes", "class_sections", "class_list")),
    Sheet("subjects", "Subjects", "One row per course code.", [
        C("code", "Code", True, "", ("subject_id", "subject_code", "course_code", "course_id", "paper_code"), "CS501"),
        C("name", "Subject", True, "", ("subject_name", "course_name", "course_title", "title", "subject_title"),
          "Operating Systems"),
        C("department", "Department", False, "", ("dept", "branch", "offering_department"), "CSE"),
        C("subject_type", "Type", False, "theory or lab", ("type", "category", "course_type"), "theory"),
    ], ("courses", "course_list", "subject_list")),
    Sheet("faculty", "Faculty", "One row per faculty member.", [
        C("employee_id", "Employee ID", True, "", ("faculty_id", "emp_id", "emp_code", "staff_id", "employee_code", "id"),
          "F001"),
        C("name", "Name", True, "", ("faculty_name", "employee_name", "staff_name", "full_name"), "Faculty Name"),
        C("email", "Email", False, "Used to link the person's sign-in to their timetable",
          ("email_id", "mail", "official_email", "e_mail"), "name@college.edu"),
        C("department", "Department", False, "", ("dept", "branch", "school"), "CSE"),
        C("max_periods_per_day", "Max periods per day", False, "", ("max_day", "daily_limit", "max_hours_per_day"), 5),
        C("max_periods_per_week", "Max periods per week", False, "",
          ("max_week", "weekly_limit", "workload", "max_hours_per_week"), 18),
    ], ("staff", "teachers", "faculty_list")),
    Sheet("rooms", "Rooms", "One row per classroom, lecture hall or lab.", [
        C("name", "Room", True, "", ("room_name", "room_no", "room_number", "room_id", "hall", "venue"), "LT202"),
        C("room_type", "Type", False, "classroom, lecture_hall or lab", ("type", "category", "room_category"), "classroom"),
        C("capacity", "Capacity", True, "", ("seats", "seating_capacity", "occupancy", "size"), 60),
        C("building", "Building", False, "", ("block", "tower"), "Block A"),
        C("campus", "Campus", False, "Leave empty if you have one campus", ("campus", "location"), "Central Campus"),
    ], ("classrooms", "venues", "room_list")),
    Sheet("requirements", "Requirements", "What each section studies, with whom, and how often.", [
        C("section", "Section", True, "As in Sections", ("class", "class_id", "class_name", "section_name", "batch"), "CSE-5A"),
        C("department", "Department", False, "Only if section names repeat, such as A and B",
          ("dept", "branch", "programme", "program"), ""),
        C("semester", "Semester", False, "Only if section names repeat", ("sem",), ""),
        C("subject", "Subject code", True, "As in Subjects",
          ("subject_id", "subject_code", "course_code", "code", "course"), "CS501"),
        C("faculty", "Faculty ID", True, "As in Faculty (ID, email or full name)",
          ("faculty_id", "employee_id", "emp_id", "teacher", "faculty_name", "staff"), "F001"),
        C("weekly_periods", "Periods per week", False, "",
          ("periods", "hours_per_week", "weekly_hours", "periods_per_week", "credits", "hours"), 4),
        C("sessions", "Sessions per week", False, "Instead of periods, if a session has several periods",
          ("sessions_per_week", "weekly_sessions"), ""),
        C("session_length", "Periods per session", False, "2 for a double period. Labs default to 2",
          ("duration_periods", "duration", "block", "consecutive_periods"), 1),
        C("requires_lab", "Lab", False, "yes or no", ("is_lab", "lab_required", "requires_lab", "practical"), "no"),
        C("combined_group", "Joint class", False,
          "Same text for every section taught together in one room", ("combined", "combined_with", "joint", "merge_group"), ""),
        C("elective_basket", "Elective basket", False,
          "Same text for electives that run at the same time", ("elective", "elective_group", "basket", "elective_slot"), ""),
        C("expected_students", "Students taking it", False, "Only if fewer than the whole section",
          ("enrolled", "enrolment", "enrollment", "registered"), ""),
    ], ("offerings", "course_offerings", "allocation", "course_allocation", "workload", "faculty_allocation")),
    Sheet("qualifications", "Qualifications", "Optional. Who may teach what.", [
        C("faculty", "Faculty ID", True, "", ("faculty_id", "employee_id", "emp_id", "teacher"), "F001"),
        C("subject", "Subject code", True, "", ("subject_id", "subject_code", "course_code", "code"), "CS501"),
    ], ("faculty_subjects", "eligibility", "subject_mapping")),
    Sheet("availability", "Availability", "Optional. Hours a faculty member cannot, or prefers to, teach.", [
        C("faculty", "Faculty ID", True, "", ("faculty_id", "employee_id", "emp_id", "teacher"), "F001"),
        C("day", "Day", True, "", ("weekday",), "Monday"),
        C("start_time", "From", True, "24-hour HH:MM", ("start", "start_time", "from_time"), "09:00"),
        C("end_time", "To", True, "24-hour HH:MM", ("end", "end_time", "to_time"), "11:00"),
        C("kind", "Kind", False, "unavailable or preferred", ("type", "status"), "unavailable"),
        C("reason", "Reason", False, "", ("note", "remarks", "comment"), "Research meeting"),
    ], ("faculty_availability", "unavailable", "unavailability", "preferences")),
    Sheet("timings", "Timings", "Optional. The weekly periods. Leave Semester empty to use them for all.", [
        C("semester", "Semester", False, "Empty = every semester", ("sem",), ""),
        C("department", "Department", False, "Empty = every department", ("dept", "branch"), ""),
        C("day", "Day", True, "", ("weekday",), "Monday"),
        C("period", "Period", True, "", ("period_name", "slot", "hour", "period_no"), "Period 1"),
        C("start_time", "From", True, "24-hour HH:MM", ("start", "start_time", "from_time"), "09:00"),
        C("end_time", "To", True, "24-hour HH:MM", ("end", "end_time", "to_time"), "09:50"),
        C("is_break", "Break", False, "yes for tea and lunch breaks", ("break", "is_break"), "no"),
    ], ("time_slots", "timeslots", "periods", "bell_schedule", "grid")),
]
BY_KEY = {s.key: s for s in SHEETS}


def slug(value) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _column_for(sheet: Sheet, header: str) -> str | None:
    h = slug(header)
    for exact in (True, False):
        for column in sheet.columns:
            names = {slug(column.title), column.name, *map(slug, column.aliases)}
            if h in names if exact else any(h == n.rstrip("s") or h.rstrip("s") == n for n in names):
                return column.name
    return None


def _mapping(sheet: Sheet, headers: list) -> dict[int, str]:
    found, used = {}, set()
    for i, header in enumerate(headers):
        name = _column_for(sheet, header)
        if name and name not in used:
            found[i] = name
            used.add(name)
    return found


def recognise(title: str, headers: list) -> Sheet | None:
    """Which kind of data is this? The sheet name wins; otherwise the best column match."""
    name = slug(title)
    for sheet in SHEETS:
        if name in {sheet.key, slug(sheet.title), *sheet.aliases}:
            if all(c.name in _mapping(sheet, headers).values() for c in sheet.columns if c.required):
                return sheet
    best, best_score = None, 0.0
    for sheet in SHEETS:
        mapped = set(_mapping(sheet, headers).values())
        if not all(c.name in mapped for c in sheet.columns if c.required):
            continue
        filled = sum(1 for h in headers if slug(h))
        score = len(mapped) / max(filled, 1) + 0.05 * len(mapped)
        if score > best_score:
            best, best_score = sheet, score
    return best


# ---------------------------------------------------------------------- reading files
def read_tables(files: list[tuple[str, bytes]]) -> list[tuple[str, list[list]]]:
    """[(sheet name, rows)] for every sheet of every file."""
    tables = []
    for filename, content in files:
        lower = filename.lower()
        if lower.endswith((".xlsx", ".xlsm")):
            try:
                book = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
            except Exception as exc:
                raise ValueError(f"'{filename}' could not be opened as an Excel workbook.") from exc
            for ws in book.worksheets:
                tables.append((ws.title, [list(r) for r in ws.iter_rows(values_only=True)]))
        elif lower.endswith((".csv", ".txt", ".tsv")):
            try:
                text = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = content.decode("cp1252", errors="replace")
            delimiter = "\t" if lower.endswith(".tsv") else ","
            stem = re.sub(r"\.[^.]+$", "", filename.rsplit("/", 1)[-1])
            tables.append((stem, list(csv.reader(io.StringIO(text), delimiter=delimiter))))
        elif lower.endswith(".xls"):
            raise ValueError(f"'{filename}' is an old Excel format. Save it as .xlsx and try again.")
        else:
            raise ValueError(f"'{filename}' is not supported. Use .xlsx or .csv files.")
    return tables


def _header_row(rows: list[list]) -> int | None:
    """Skip titles above the table: the header is the first row that matches a sheet."""
    for i, row in enumerate(rows[:15]):
        if sum(1 for v in row if slug(v)) >= 2 and recognise("", row):
            return i
    return None


# ---------------------------------------------------------------------- cell parsing
def text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", " ", str(value)).strip()


def whole(value, label, low, high, errors, required=False):
    raw = text(value)
    if not raw:
        if required:
            errors.append(f"{label} is missing")
        return None
    match = re.fullmatch(r"(\d+)(?:\.0+)?", raw)
    if not match or not low <= int(match.group(1)) <= high:
        errors.append(f"{label} '{raw}' must be a whole number from {low} to {high}")
        return None
    return int(match.group(1))


def yes(value) -> bool:
    return slug(value) in {"yes", "y", "true", "1", "lab", "practical", "laboratory"}


def clock(value, label, errors) -> str | None:
    if isinstance(value, (datetime, time)):
        return f"{value.hour:02d}:{value.minute:02d}"
    raw = text(value).upper().replace(".", ":")
    for pattern in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p"):
        try:
            return datetime.strptime(raw, pattern).strftime("%H:%M")
        except ValueError:
            continue
    errors.append(f"{label} '{raw}' is not a time. Use HH:MM, for example 14:30")
    return None


ROOM_TYPES = {"lab": "lab", "laboratory": "lab", "lecture_hall": "lecture_hall", "hall": "lecture_hall",
              "auditorium": "lecture_hall", "seminar_hall": "lecture_hall", "lecture_theatre": "lecture_hall"}


def room_type(value) -> str:
    s = slug(value)
    if "lab" in s:
        return "lab"
    return ROOM_TYPES.get(s, "classroom")


# ---------------------------------------------------------------------- the import itself
@dataclass
class SheetResult:
    key: str
    title: str
    source: str
    rows: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    errors: list[dict] = field(default_factory=list)


class Importer:
    def __init__(self, db: Session):
        self.db = db
        self.results: list[SheetResult] = []
        self.ignored: list[str] = []
        self.sections = db.query(ClassSection).all()
        self.subjects = {s.code.lower(): s for s in db.query(Subject)}
        self.rooms = {((r.building or "").lower(), r.name.lower()): r for r in db.query(Room)}
        self.faculty = {f.employee_id.lower(): f for f in db.query(Faculty)}
        self.section_alias: dict[str, ClassSection] = {}
        self.lab_subjects: set[str] = set()
        self.timing_rows: dict[tuple, dict[str, list]] = {}
        self.timing_result: SheetResult | None = None

    def run(self, files: list[tuple[str, bytes]]) -> dict:
        tables: dict[str, list] = defaultdict(list)
        for title, rows in read_tables(files):
            start = _header_row(rows)
            sheet = recognise(title, rows[start]) if start is not None else None
            if sheet is None:
                if any(any(slug(v) for v in r) for r in rows) and slug(title) not in {"instructions", "readme"}:
                    self.ignored.append(title)
                continue
            tables[sheet.key].append((title, _mapping(sheet, rows[start]), start, rows))
        if not tables:
            raise ValueError(
                "No timetable data was recognised. Each sheet needs a header row with columns such "
                "as Section, Department and Semester. Download the template to see an example."
            )
        for sheet in SHEETS:  # order matters: sections before requirements
            for title, mapping, start, rows in tables.get(sheet.key, ()):
                result = SheetResult(sheet.key, sheet.title, title)
                self.results.append(result)
                handler = getattr(self, f"_{sheet.key}")
                seen: dict = {}
                for number, row in enumerate(rows[start + 1:], start=start + 2):
                    values = {name: row[i] if i < len(row) else None for i, name in mapping.items()}
                    if not any(text(v) for v in values.values()):
                        continue
                    result.rows += 1
                    if result.rows > MAX_ROWS:
                        raise ValueError(f"'{title}' has more than {MAX_ROWS} rows.")
                    errors: list[str] = []
                    outcome = handler(values, errors, seen, number)
                    if errors:
                        result.errors.append({
                            "row": number, "errors": errors,
                            "data": {k: text(v) for k, v in values.items() if text(v)},
                        })
                    elif outcome:
                        setattr(result, outcome, getattr(result, outcome) + 1)
                self.db.flush()
        self._save_timings()
        return self.summary()

    def summary(self) -> dict:
        n_errors = sum(len(r.errors) for r in self.results)
        return {
            "can_import": n_errors == 0 and any(r.created or r.updated for r in self.results),
            "error_count": n_errors,
            "created": sum(r.created for r in self.results),
            "updated": sum(r.updated for r in self.results),
            "ignored_sheets": self.ignored,
            "sheets": [
                {**{k: getattr(r, k) for k in (
                    "key", "title", "source", "rows", "created", "updated", "unchanged")},
                 "errors": r.errors[:200], "error_count": len(r.errors)}
                for r in self.results
            ],
        }

    # -- helpers ------------------------------------------------------------------------
    @staticmethod
    def _duplicate(seen, key, number, errors, what) -> bool:
        if key in seen:
            errors.append(f"{what} is repeated (first seen on row {seen[key]})")
            return True
        seen[key] = number
        return False

    def _save(self, existing, model, values: dict):
        if existing is None:
            record = model(**values)
            self.db.add(record)
            return record, "created"
        changed = False
        for name, value in values.items():
            if value is not None and getattr(existing, name) != value:
                setattr(existing, name, value)
                changed = True
        return existing, "updated" if changed else "unchanged"

    def find_section(self, value, errors, department="", semester=""):
        name = text(value).lower()
        if name in self.section_alias:
            return self.section_alias[name]
        pool = [
            s for s in self.sections
            if (not text(department) or s.department.lower() == text(department).lower())
            and (not text(semester) or str(s.semester) == text(semester))
        ]
        matches = [s for s in pool if s.name.lower() == name]
        if not matches and len(name) == 1 and text(department):  # "A" of CSE, semester 5
            matches = [s for s in pool if s.name.lower().endswith(name)]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            errors.append(
                f"Section '{text(value)}' matches several sections. Add Department and Semester columns"
            )
        else:
            errors.append(f"Section '{text(value)}' is not in the Sections list" if name else "Section is missing")
        return None

    def find_subject(self, value, errors):
        subject = self.subjects.get(text(value).lower())
        if subject is None:
            errors.append(f"Subject '{text(value)}' is not in the Subjects list" if text(value) else "Subject is missing")
        return subject

    def find_faculty(self, value, errors):
        key = text(value).lower()
        found = self.faculty.get(key)
        if found is None and key:
            matches = [f for f in self.faculty.values() if key in (f.email.lower(), f.name.lower())]
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                errors.append(f"More than one faculty member is called '{text(value)}'. Use the employee ID")
                return None
        if found is None:
            errors.append(f"Faculty '{text(value)}' is not in the Faculty list" if key else "Faculty is missing")
        return found

    # -- one handler per sheet ----------------------------------------------------------
    def _sections(self, v, errors, seen, number):
        name, department = text(v.get("name")), text(v.get("department"))
        code = text(v.get("code"))
        if not name and not code:
            errors.append("Section is missing")
        if not department:
            errors.append("Department is missing")
        semester = whole(v.get("semester"), "Semester", 1, 8, errors, True)
        year = whole(v.get("academic_year"), "Year", 1, 4, errors) or (semester and (semester + 1) // 2)
        students = whole(v.get("student_count"), "Students", 1, 500, errors)
        if code and len(name) <= 2:  # "CSE301" + "A"
            name = f"{code}-{name}" if name else code
        elif len(name) == 1 and semester:  # only "A": make it readable on its own
            name = f"{department}-{semester}{name}"
        if errors or self._duplicate(seen, (department.lower(), semester, name.lower()), number, errors, f"Section '{name}'"):
            return None
        existing = next(
            (s for s in self.sections if s.name.lower() == name.lower()
             and s.department.lower() == department.lower() and s.semester == semester), None)
        record, outcome = self._save(existing, ClassSection, dict(
            name=name, department=department, semester=semester, academic_year=year,
            student_count=students, campus=text(v.get("campus")) or None))
        if existing is None:
            self.sections.append(record)
        if code:
            self.section_alias[code.lower()] = record
        return outcome

    def _subjects(self, v, errors, seen, number):
        code, name = text(v.get("code")).upper(), text(v.get("name"))
        if not code:
            errors.append("Code is missing")
        elif len(code) > 20:
            errors.append(f"Code '{code}' is longer than 20 characters")
        if not name:
            errors.append("Subject name is missing")
        if errors or self._duplicate(seen, code, number, errors, f"Subject {code}"):
            return None
        existing = self.subjects.get(code.lower())
        department = text(v.get("department")) or (None if existing else "General")
        record, outcome = self._save(existing, Subject, dict(code=code, name=name, department=department))
        self.subjects[code.lower()] = record
        if room_type(v.get("subject_type")) == "lab" or re.search(r"\b(lab|laboratory|practical)\b", name, re.I):
            self.lab_subjects.add(code.lower())
        return outcome

    def _faculty(self, v, errors, seen, number):
        code, name = text(v.get("employee_id")), text(v.get("name"))
        if not code:
            errors.append("Employee ID is missing")
        if not name:
            errors.append("Name is missing")
        email = text(v.get("email")).lower()
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            errors.append(f"Email '{email}' is not valid")
        existing = self.faculty.get(code.lower())
        if not email:
            email = existing.email if existing else f"{slug(code)}@unassigned.local"
        clash = next((f for f in self.faculty.values()
                      if f.email.lower() == email and f.employee_id.lower() != code.lower()), None)
        if clash:
            errors.append(f"Email '{email}' already belongs to {clash.name} ({clash.employee_id})")
        per_day = whole(v.get("max_periods_per_day"), "Max periods per day", 1, 12, errors)
        per_week = whole(v.get("max_periods_per_week"), "Max periods per week", 1, 60, errors)
        if errors or self._duplicate(seen, code.lower(), number, errors, f"Employee ID {code}"):
            return None
        department = text(v.get("department")) or (None if existing else "General")
        record, outcome = self._save(existing, Faculty, dict(
            employee_id=code, name=name, email=email, department=department,
            max_periods_per_day=per_day, max_periods_per_week=per_week))
        self.faculty[code.lower()] = record
        return outcome

    def _rooms(self, v, errors, seen, number):
        name, building = text(v.get("name")), text(v.get("building")) or None
        if not name:
            errors.append("Room is missing")
        capacity = whole(v.get("capacity"), "Capacity", 1, 2000, errors, True)
        key = ((building or "").lower(), name.lower())
        if errors or self._duplicate(seen, key, number, errors, f"Room '{name}'"):
            return None
        record, outcome = self._save(self.rooms.get(key), Room, dict(
            name=name, building=building, capacity=capacity,
            room_type=room_type(v.get("room_type")), campus=text(v.get("campus")) or None))
        self.rooms[key] = record
        return outcome

    def _requirements(self, v, errors, seen, number):
        self.db.flush()
        section = self.find_section(v.get("section"), errors, v.get("department"), v.get("semester"))
        subject = self.find_subject(v.get("subject"), errors)
        faculty = self.find_faculty(v.get("faculty"), errors)
        length = whole(v.get("session_length"), "Periods per session", 1, 6, errors)
        sessions = whole(v.get("sessions"), "Sessions per week", 1, 35, errors)
        periods = whole(v.get("weekly_periods"), "Periods per week", 1, 35, errors, required=not sessions)
        if sessions and not periods:
            periods = sessions * (length or 1)
        expected = whole(v.get("expected_students"), "Students taking it", 1, 1000, errors)
        if errors:
            return None
        if self._duplicate(seen, (section.id, subject.id), number, errors, f"{subject.code} for {section.name}"):
            return None
        lab = yes(v["requires_lab"]) if text(v.get("requires_lab")) else subject.code.lower() in self.lab_subjects
        existing = self.db.query(CourseOffering).filter_by(
            class_id=section.id, subject_id=subject.id).first()
        values = dict(
            class_id=section.id, subject_id=subject.id, faculty_id=faculty.id, weekly_periods=periods,
            session_length=length, requires_lab=lab, expected_students=expected,
            combined_group=text(v.get("combined_group")) or None,
            elective_basket=text(v.get("elective_basket")) or None)
        return self._save(existing, CourseOffering, values)[1]

    def _qualifications(self, v, errors, seen, number):
        self.db.flush()
        faculty = self.find_faculty(v.get("faculty"), errors)
        subject = self.find_subject(v.get("subject"), errors)
        if errors or self._duplicate(seen, (faculty.id, subject.id), number, errors, "This pair"):
            return None
        if self.db.query(FacultySubject).filter_by(faculty_id=faculty.id, subject_id=subject.id).first():
            return "unchanged"
        self.db.add(FacultySubject(faculty_id=faculty.id, subject_id=subject.id))
        return "created"

    def _availability(self, v, errors, seen, number):
        self.db.flush()
        faculty = self.find_faculty(v.get("faculty"), errors)
        prefix = slug(v.get("day"))[:3]
        day = next((d for d in VALID_DAYS if prefix and d.lower().startswith(prefix)), None)
        if day is None:
            errors.append(f"Day '{text(v.get('day'))}' is not a weekday name")
        start, end = clock(v.get("start_time"), "From", errors), clock(v.get("end_time"), "To", errors)
        if start and end and start >= end:
            errors.append(f"'To' ({end}) must be later than 'From' ({start})")
        if errors or self._duplicate(seen, (faculty.id, day, start, end), number, errors, "This time"):
            return None
        available = slug(v.get("kind")).startswith(("prefer", "avail"))
        values = dict(faculty_id=faculty.id, day=day, start_time=start, end_time=end, is_available=available)
        existing = self.db.query(FacultyAvailability).filter_by(**values).first()
        return self._save(existing, FacultyAvailability, {**values, "reason": text(v.get("reason")) or None})[1]


    def _timings(self, v, errors, seen, number):
        semester = whole(v.get("semester"), "Semester", 1, 8, errors)
        department = text(v.get("department")) or None
        prefix = slug(v.get("day"))[:3]
        day = next((d for d in VALID_DAYS if prefix and d.lower().startswith(prefix)), None)
        if day is None:
            errors.append(f"Day '{text(v.get('day'))}' is not a weekday name")
        name = text(v.get("period"))
        name = f"Period {name}" if name.isdigit() else name
        if not name:
            errors.append("Period is missing")
        start, end = clock(v.get("start_time"), "From", errors), clock(v.get("end_time"), "To", errors)
        if start and end and start >= end:
            errors.append(f"'To' ({end}) must be later than 'From' ({start})")
        if errors:
            return None
        periods = self.timing_rows.setdefault((semester, department), {}).setdefault(day, [])
        for other_start, other_end, other_name, _ in periods:
            if start < other_end and other_start < end:
                errors.append(f"{day} {name} ({start}-{end}) overlaps {other_name} ({other_start}-{other_end})")
                return None
        periods.append((start, end, name, yes(v.get("is_break"))))
        self.timing_result = self.results[-1]
        return None

    def _save_timings(self):
        """One saved timing grid per semester (and department, if the file names one)."""
        semesters = sorted({s.semester for s in self.sections})
        for (semester, department), by_day in self.timing_rows.items():
            days, breaks, lunch = [], {}, None
            for day in VALID_DAYS:
                slots = [p for p in sorted(by_day.get(day, ())) if not p[3]]
                if not slots:
                    continue
                days.append({"day": day, "is_half_day": False, "slots": [
                    {"name": n, "start_time": s, "end_time": e} for s, e, n, _ in slots]})
                for s, e, n, is_break in sorted(by_day[day]):
                    if is_break:
                        breaks[(s, e)] = {"name": n, "start_time": s, "end_time": e, "is_lunch": False}
            if not days:
                continue
            fullest = max(len(d["slots"]) for d in days)
            for d in days:
                d["is_half_day"] = len(d["slots"]) <= fullest // 2 + 1 and len(d["slots"]) < fullest
            minutes = lambda b: (int(b[1][:2]) - int(b[0][:2])) * 60 + int(b[1][3:]) - int(b[0][3:])  # noqa: E731
            if breaks:
                longest = max(breaks, key=minutes)
                if minutes(longest) >= 30:
                    lunch = {**breaks.pop(longest), "is_lunch": True}
            every = [s for d in days for s in d["slots"]]
            first = days[0]["slots"][0]
            values = dict(
                days=days, breaks=[breaks[k] for k in sorted(breaks)], lunch_break=lunch,
                working_hours_start=min(s["start_time"] for s in every),
                working_hours_end=max(s["end_time"] for s in every),
                period_duration=max(15, min(180, minutes((first["start_time"], first["end_time"])))),
                transition_duration=0, is_active=True)
            for target in [semester] if semester else semesters:
                existing = self.db.query(TimetableConfig).filter(
                    TimetableConfig.semester == target,
                    TimetableConfig.department == department if department
                    else TimetableConfig.department.is_(None),
                ).first()
                _, outcome = self._save(
                    existing, TimetableConfig, dict(semester=target, department=department, **values))
                setattr(self.timing_result, outcome, getattr(self.timing_result, outcome) + 1)


def import_files(db: Session, files: list[tuple[str, bytes]], commit: bool) -> dict:
    """Validate, and save only when `commit` is set and there are no errors at all."""
    try:
        importer = Importer(db)
        with db.no_autoflush:
            summary = importer.run(files)
        if commit and summary["error_count"] == 0:
            db.commit()
            summary["committed"] = True
        else:
            db.rollback()
            summary["committed"] = False
        return summary
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------- template
def write_workbook(data: dict[str, list[dict]] | None = None, instructions: bool = True) -> bytes:
    """An .xlsx with one sheet per kind of data: empty with examples, or filled with `data`."""
    book = Workbook()
    book.remove(book.active)
    ink, line = "1E293B", PatternFill("solid", fgColor="1E293B")
    if instructions:
        ws = book.create_sheet("Instructions")
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 26, 96
        rows = [
            ("OptiSched data workbook", ""),
            ("How to use it", "Fill in one sheet at a time, from left to right. Columns marked * are required."),
            ("Import", "In OptiSched open Academic data, choose Import, and select this file. You see a preview first."),
            ("Example rows", "Rows in grey italics are examples. Replace or delete them before importing."),
            ("Updating", "Import the file again after changes. Existing records are updated, not duplicated."),
            ("Joint classes", "Give every section that sits together the same text in 'Joint class'. Subject codes may differ."),
            ("Electives", "Give electives that run at the same time the same text in 'Elective basket'."),
            ("", ""),
        ]
        for sheet in SHEETS:
            rows.append((sheet.title, sheet.purpose))
        for r, (a, b) in enumerate(rows, start=1):
            ws.cell(r, 1, a).font = Font(bold=True, size=14 if r == 1 else 11, color=ink)
            ws.cell(r, 2, b).alignment = Alignment(wrap_text=True, vertical="top")
    for sheet in SHEETS:
        ws = book.create_sheet(sheet.title)
        ws.freeze_panes = "A2"
        for i, column in enumerate(sheet.columns, start=1):
            cell = ws.cell(1, i, column.title + (" *" if column.required else ""))
            cell.font, cell.fill = Font(bold=True, color="FFFFFF"), line
            cell.alignment = Alignment(vertical="center")
            ws.column_dimensions[get_column_letter(i)].width = max(14, len(column.title) + 6)
            if data is None:
                example = ws.cell(2, i, column.example if column.example != "" else None)
                example.font = Font(italic=True, color="94A3B8")
        for r, record in enumerate((data or {}).get(sheet.key, ()), start=2):
            for i, column in enumerate(sheet.columns, start=1):
                ws.cell(r, i, record.get(column.name))
        lists = {"room_type": '"classroom,lecture_hall,lab"', "requires_lab": '"yes,no"',
                 "kind": '"unavailable,preferred"', "day": f'"{",".join(VALID_DAYS)}"'}
        for i, column in enumerate(sheet.columns, start=1):
            if column.name in lists:
                rule = DataValidation(type="list", formula1=lists[column.name], allow_blank=True)
                ws.add_data_validation(rule)
                letter = get_column_letter(i)
                rule.add(f"{letter}2:{letter}2000")
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
