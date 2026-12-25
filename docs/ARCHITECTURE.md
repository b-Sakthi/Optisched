# Architecture

```mermaid
flowchart LR
    U["Administrator, faculty, student"] --> W["Web app<br/>optisched/ (Next.js)"]
    W -->|"REST + session token"| A["API<br/>backend/app/api (FastAPI)"]
    A --> S["Services<br/>backend/app/services"]
    S --> E["Scheduling engine<br/>backend/app/scheduling"]
    S --> D[("MySQL / PostgreSQL / SQLite")]
    X["Excel or CSV files"] -->|import| S
    S -->|"Excel, CSV, calendar"| X
```

Each layer only knows the one below it. The engine has no database or web code: it receives a `Problem` and returns a `Solution`, so an algorithm can be replaced or tested alone.

## How a timetable is made

```mermaid
sequenceDiagram
    participant W as Web app
    participant J as jobs.py
    participant B as problem_builder.py
    participant E as engine.py
    participant V as validator.py
    W->>J: POST /api/timetable/jobs
    J->>B: read the database, check capacity, build the Problem
    B->>E: solve(problem, method, time limit)
    E-->>W: progress (time, violations, penalty)
    E->>B: best assignment
    B->>V: finished rows (day, time, room, people)
    V-->>J: accepted, or the list of problems
    J-->>W: draft saved
    W->>J: publish: checked again, then visible to everyone
```

The validator never sees the engine's data. It checks finished rows only, so an engine bug cannot hide itself. It runs after generation, after every manual move and before publishing.

## Backend modules

| Path in `backend/app` | Purpose |
|---|---|
| `scheduling/problem.py` | Data the algorithms work on, and the `Rules` |
| `scheduling/evaluate.py` | The only definition of every constraint and its cost |
| `scheduling/constructive.py`, `annealing.py`, `genetic.py` | Baselines |
| `scheduling/cpsat.py` | Exact CP-SAT model |
| `scheduling/hybrid.py` | Proposed method |
| `scheduling/engine.py` | `solve()`, the list of methods, explanation of impossible data |
| `services/problem_builder.py` | Database to `Problem`, and `Solution` to timetable rows |
| `services/validator.py` | Independent check of finished rows |
| `services/metrics.py` | Scores rows again after a manual change |
| `services/editing.py` | Legal moves for a class, with reasons for the others |
| `services/importer.py`, `export.py` | Excel and CSV in; Excel, CSV and calendar out |
| `services/reports.py` | Room history, who is free, meeting times, utilisation, workload |
| `services/jobs.py` | Background generation and comparison, with progress and stop |
| `services/published.py` | Which published version is in force for each section |
| `core/auth.py` | Sign-in modes and roles |
| `db/migrate.py` | Adds missing tables and columns to an existing database |

`main.py` holds the create, read, update and delete endpoints for academic records. The interactive API reference is at `/docs` on the backend.

## Database

```mermaid
erDiagram
    classes ||--o{ course_offerings : studies
    subjects ||--o{ course_offerings : "is taught in"
    faculty ||--o{ course_offerings : teaches
    faculty ||--o{ faculty_subjects : "may teach"
    subjects ||--o{ faculty_subjects : ""
    faculty ||--o{ faculty_availability : "is unavailable or prefers"
    published_timetables ||--o{ published_timetable_entries : contains
    academic_terms |o--o{ published_timetables : "applies in"
    classes ||--o{ published_timetable_entries : ""
    subjects ||--o{ published_timetable_entries : ""
    faculty ||--o{ published_timetable_entries : ""
    rooms ||--o{ published_timetable_entries : ""
    timetable_configs { string department int semester json days }
    scheduling_rules { json values }
    timetable_drafts { string title json payload }
    users { string email string role }
```

- `classes` are student sections. `course_offerings` is the weekly requirement: section, subject, teacher, periods, and optionally `session_length`, `combined_group` (joint class), `elective_basket` and `expected_students`.
- A published timetable is never overwritten. Publishing creates a new version with the dates it is in force, which is what makes "how many classes were held in LT202" answerable.
- Publishing one section does not disturb the others: for each section, the newest active version that contains it is in force.

## Decisions worth knowing

| Decision | Reason |
|---|---|
| One evaluator for all methods | The comparison is only fair if every method optimises the same thing |
| Identical weekly sessions share variables in CP-SAT, and so do interchangeable rooms | Much smaller model than one variable per lesson, slot and room |
| Generation runs as a background job in the API process | No extra server to install. The API must therefore run as **one** process |
| Schema changes only add tables and nullable columns | An older database keeps working with its data |
