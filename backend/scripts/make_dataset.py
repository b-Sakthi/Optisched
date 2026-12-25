"""Creates synthetic two-campus university datasets in the OptiSched workbook format.

    python -m scripts.make_dataset                 writes Sample_Dataset/OptiSched_Demo_Dataset.xlsx
    python -m scripts.make_dataset --size large --out big.xlsx

Everything here is invented for demonstrations and experiments. It follows the structure
described in the project notes (two campuses, 08:00-18:00 day, joint classes with different
course codes, open electives across departments) but it is NOT real university data.
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

CENTRAL, QUASAR = "Central Campus", "Quasar Campus"
DEPARTMENTS = [
    # name, code, campus, sections per semester
    ("CSE", "CSE", CENTRAL, 3),
    ("Cloud Computing", "CLD", QUASAR, 2),
    ("AI & ML", "AIM", QUASAR, 2),
    ("Data Science", "DSC", CENTRAL, 2),
    ("Information Technology", "INT", CENTRAL, 2),
    ("Cyber Security", "CYB", QUASAR, 2),
    ("Electronics", "ECE", CENTRAL, 3),
    ("Robotics", "ROB", QUASAR, 2),
]
SIZES = {"small": 2, "medium": 4, "large": 8}
SEMESTERS = (3, 5, 7)
THEORY = {
    3: ["Data Structures", "Digital Systems", "Discrete Mathematics", "Object Oriented Programming"],
    5: ["Operating Systems", "Computer Networks", "Database Systems", "Software Engineering"],
    7: ["Distributed Systems", "Information Security", "Project Management", "Machine Learning"],
}
LABS = {
    3: ["Data Structures Lab", "Programming Lab"],
    5: ["Networks Lab", "Database Lab"],
    7: ["Systems Lab"],
}
PERIODS = [
    ("Period 1", "08:00", "08:55"), ("Period 2", "09:00", "09:55"), ("Period 3", "10:00", "10:55"),
    ("Tea break", "10:55", "11:10"),
    ("Period 4", "11:10", "12:05"), ("Period 5", "12:10", "13:05"),
    ("Lunch", "13:05", "14:00"),
    ("Period 6", "14:00", "14:55"), ("Period 7", "15:00", "15:55"), ("Period 8", "16:00", "16:55"),
    ("Period 9", "17:00", "17:55"),
]
WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def make(size: str = "medium", seed: int = 7, room_slack: float = 1.35) -> dict[str, list[dict]]:
    """`room_slack` = classroom slots available / classroom periods needed."""
    rng = random.Random(seed)
    departments = DEPARTMENTS[: SIZES[size]]
    data: dict[str, list[dict]] = {k: [] for k in (
        "sections", "subjects", "faculty", "rooms", "requirements", "qualifications",
        "availability", "timings")}
    faculty: list[dict] = []

    def teacher(department: str, code: str, need: int, avoid=()) -> str:
        """A faculty member of this department with enough weekly load left."""
        for f in faculty:
            if f["department"] == department and f["_load"] + need <= 15 and f["_courses"] < 5 and f["employee_id"] not in avoid:
                f["_load"] += need
                f["_courses"] += 1
                return f["employee_id"]
        n = 1 + sum(f["department"] == department for f in faculty)
        f = {
            "employee_id": f"{code}{n:02d}", "name": f"Prof. {code}-{n:02d}",
            "email": f"{code.lower()}{n:02d}@example.edu", "department": department,
            "max_periods_per_day": 5, "max_periods_per_week": 18, "_load": need, "_courses": 1,
        }
        faculty.append(f)
        return f["employee_id"]

    qualified = set()

    def require(section, subject, who, periods, lab=False, joint=None, basket=None, students=None):
        data["requirements"].append({
            "section": section, "subject": subject, "faculty": who, "weekly_periods": periods,
            "session_length": 2 if lab else 1, "requires_lab": "yes" if lab else "no",
            "combined_group": joint, "elective_basket": basket, "expected_students": students,
        })
        qualified.add((who, subject))

    def subject(code, name, department, kind="theory"):
        if not any(s["code"] == code for s in data["subjects"]):
            data["subjects"].append(
                {"code": code, "name": name, "department": department, "subject_type": kind})

    sections: dict[tuple[str, int], list[dict]] = {}
    for department, code, campus, per_semester in departments:
        for semester in SEMESTERS:
            sections[(department, semester)] = [{
                "name": f"{code}-{semester}{'ABC'[i]}", "department": department,
                "semester": semester, "academic_year": (semester + 1) // 2,
                "student_count": rng.randrange(44, 61), "campus": campus,
            } for i in range(per_semester)]
            data["sections"].extend(sections[(department, semester)])

    for department, code, _, _ in departments:
        for semester in SEMESTERS:
            group = sections[(department, semester)]
            for n, name in enumerate(THEORY[semester], start=1):
                subject(f"{code}{semester}0{n}", name, department)
                for s in group:
                    periods = 4 if n <= 2 else 3
                    require(s["name"], f"{code}{semester}0{n}", teacher(department, code, periods), periods)
            for n, name in enumerate(LABS[semester], start=1):
                subject(f"{code}{semester}1{n}L", name, department, "lab")
                for s in group:
                    require(s["name"], f"{code}{semester}1{n}L", teacher(department, code, 2), 2, lab=True)
            if semester == 5:  # two professional electives in parallel, whole department
                basket = f"PE-{code}-5"
                avoid: list[str] = []
                for n, name in enumerate(["Elective: Data Mining", "Elective: Mobile Computing"], start=1):
                    subject(f"{code}5E{n}", name, department)
                    who = teacher(department, code, 3, avoid)
                    avoid.append(who)
                    for s in group:
                        half = s["student_count"] // 2
                        require(s["name"], f"{code}5E{n}", who, 3, basket=basket,
                                joint=f"{basket}-{n}", students=half if n == 1 else s["student_count"] - half)

    # The same subject under a different code in each department, taught jointly
    pairs = list(zip(departments[::2], departments[1::2]))
    for (dept_a, code_a, _, _), (dept_b, code_b, _, _) in pairs:
        for i in range(2):
            who = teacher("Sciences", "SC", 2)
            for department, code, number in ((dept_a, code_a, 306), (dept_b, code_b, 406)):
                subject(f"EVS{number}{code}", "Environmental Science", "Sciences")
                s = sections[(department, 3)][i]
                require(s["name"], f"EVS{number}{code}", who, 2, joint=f"EVS-{code_a}{code_b}-{i + 1}")

    # Open electives in semester 7: every department, three subjects at the same time
    for block in range(0, len(departments), 2):
        block_departments = departments[block:block + 2]
        basket = f"OE-7-{block // 2 + 1}"
        avoid = []
        for n, name in enumerate(["Open Elective: Finance", "Open Elective: Psychology", "Open Elective: Design"], 1):
            subject(f"OE70{n}", name, "Open Electives")
            who = teacher("Open Electives", "OE", 3, avoid)
            avoid.append(who)
            for department, *_ in block_departments:
                for s in sections[(department, 7)]:
                    third = s["student_count"] // 3
                    require(s["name"], f"OE70{n}", who, 3, basket=basket, joint=f"{basket}-{n}",
                            students=third if n < 3 else s["student_count"] - 2 * third)

    # Rooms sized to the demand, so that space is genuinely scarce
    slots = 9 * len(WEEK)
    for campus, prefix, lab_prefix in ((CENTRAL, "LT", "CL"), (QUASAR, "QR", "QL")):
        home = {s["name"] for s in data["sections"] if s["campus"] == campus}
        seen, theory, labs = set(), 0, 0
        for r in data["requirements"]:
            if r["section"] not in home or r["combined_group"] in seen:
                continue
            if r["combined_group"]:
                seen.add(r["combined_group"])
            if r["requires_lab"] == "yes":
                labs += r["weekly_periods"]
            else:
                theory += r["weekly_periods"]
        n_rooms = max(3, round(theory * room_slack / slots))
        for i in range(n_rooms):
            data["rooms"].append({
                "name": f"{prefix}{2 + i // 6}{i % 6 + 1:02d}", "room_type": "classroom",
                "capacity": 50 if i % 4 == 3 else 60, "building": f"Block {'AB'[i % 2]}", "campus": campus})
        data["rooms"].append({
            "name": f"{prefix}-Hall", "room_type": "lecture_hall", "capacity": 180, "building": "Block A",
            "campus": campus})
        for i in range(2):
            data["rooms"].append({
                "name": f"{prefix}-Seminar {i + 1}", "room_type": "lecture_hall", "capacity": 120,
                "building": "Block B", "campus": campus})
        for i in range(max(2, -(-labs * 2 // slots))):
            data["rooms"].append({
                "name": f"{lab_prefix}{i + 1}", "room_type": "lab", "capacity": 60, "building": "Lab Block",
                "campus": campus})

    for f in faculty:
        if rng.random() < 0.2:
            start = rng.choice(["08:00", "14:00"])
            data["availability"].append({
                "faculty": f["employee_id"], "day": rng.choice(WEEK), "start_time": start,
                "end_time": "13:05" if start == "08:00" else "18:00", "kind": "unavailable",
                "reason": "Research day"})
        elif rng.random() < 0.25:
            for day in WEEK:
                data["availability"].append({
                    "faculty": f["employee_id"], "day": day, "start_time": "09:00", "end_time": "16:00",
                    "kind": "preferred", "reason": "Preferred hours"})
    data["faculty"] = [{k: v for k, v in f.items() if not k.startswith("_")} for f in faculty]
    data["qualifications"] = [{"faculty": f, "subject": s} for f, s in sorted(qualified)]
    data["timings"] = [
        {"day": day, "period": name, "start_time": start, "end_time": end,
         "is_break": "no" if name.startswith("Period") else "yes"}
        for day in WEEK for name, start, end in PERIODS
    ]
    return data


def make_tight(seed: int = 7) -> dict[str, list[dict]]:
    """The medium university with six periods a day and barely enough classrooms."""
    data = make("medium", seed, room_slack=1.0)
    dropped = ("Period 1", "Period 8", "Period 9")
    data["timings"] = [t for t in data["timings"] if t["period"] not in dropped]
    return data


def main() -> None:
    from app.services.importer import write_workbook

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--size", choices=SIZES, default="medium")
    parser.add_argument("--seed", type=int, default=7)
    root = Path(__file__).resolve().parents[2] / "Sample_Dataset"
    parser.add_argument("--out", type=Path, default=root / "OptiSched_Demo_Dataset.xlsx")
    args = parser.parse_args()
    data = make(args.size, args.seed)
    args.out.write_bytes(write_workbook(data))
    print(args.out, {k: len(v) for k, v in data.items()})


if __name__ == "__main__":
    main()
