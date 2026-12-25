# Work plan: where everything is

| Module | Item | Where |
|---|---|---|
| **1. Requirements and data** | Constraint specification | [CONSTRAINTS.md](CONSTRAINTS.md) |
| | Dataset format, Excel template | [USER_GUIDE.md](USER_GUIDE.md#1-bring-in-your-data), `backend/app/services/importer.py` |
| | Database design | [ARCHITECTURE.md](ARCHITECTURE.md#database), `backend/app/models/` |
| | MySQL | `DATABASE_URL=mysql://…`, see [DEPLOYMENT.md](DEPLOYMENT.md) |
| | Synthetic two-campus dataset | `backend/scripts/make_dataset.py`, `Sample_Dataset/` |
| **2. Scheduling engine** | Constructive baseline | `scheduling/constructive.py` |
| | Literature baselines | `scheduling/annealing.py`, `scheduling/genetic.py` |
| | Exact baseline | `scheduling/cpsat.py` |
| | Proposed method, pseudocode, parameters, stopping condition | [ALGORITHM.md](ALGORITHM.md), `scheduling/hybrid.py` |
| | Objective function | [CONSTRAINTS.md](CONSTRAINTS.md#soft-constraints), `scheduling/evaluate.py` |
| **3. Application** | API: import, validate, generate, conflicts, views | `backend/app/api/`, reference at `/docs` |
| | Web app | `optisched/` |
| | Conflict report | Timetable screen, `POST /api/timetable/check` |
| | Section, faculty and room views | Timetable screen, faculty and student portals |
| **4. Integration and evaluation** | Tests for every constraint and for combinations | [TESTING.md](TESTING.md) |
| | Experiments, repeated runs, limitations | [EXPERIMENTS.md](EXPERIMENTS.md) |
| | Installation | [DEPLOYMENT.md](DEPLOYMENT.md) |
| | Demonstration | Load demo university, then follow the [user guide](USER_GUIDE.md) |

## Requests from the review notes

| Request | Answer |
|---|---|
| Two campuses with shared faculty | Campus on rooms and sections, travel time, campus changes in the penalty |
| 08:00 to 18:00, at most 8 hours a day | Period timings and rule H7 |
| Joint classes and electives across departments | Rules H12 and H13 |
| At most 3 hours of continuous lectures | Rule H8 |
| Same subject under two course codes | Joint class with different codes, such as EVS306 and EVS406 |
| 60 students never in a 50-seat room | Rule H3 |
| How many classes were held in LT202 in a semester? | Reports, Room history |
| Who is free right now, as a report to download | Reports, Who is free |
| Import data in any format | Excel and CSV with the names a college already uses. Other formats, such as PDF, are not supported |
