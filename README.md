# OptiSched

**Automatic timetables for a whole university: conflict-free first, then improved for as long as you allow.**

OptiSched is the B.Tech capstone project of batch ASAC-CP-043 at Alliance University, Bengaluru. It imports the records a college already keeps in Excel, builds a timetable across campuses and departments, checks it independently, and publishes it to faculty and students.

![Next.js](https://img.shields.io/badge/Next.js-16.4-000000?style=flat-square&logo=nextdotjs)
![FastAPI](https://img.shields.io/badge/FastAPI-Python%203.13-009688?style=flat-square&logo=fastapi)
![OR-Tools](https://img.shields.io/badge/Google%20OR--Tools-CP--SAT-4285F4?style=flat-square)
![Database](https://img.shields.io/badge/Database-MySQL%20%7C%20PostgreSQL%20%7C%20SQLite-4169E1?style=flat-square)

![Median penalty of five methods on four sizes of university](docs/results/penalty.svg)

*Penalty after 30 seconds on two CPU cores, lower is better. Median of five generated universities per size, none of them used for tuning. [How this was measured](docs/EXPERIMENTS.md)*

## What it does

- **Imports** Excel and CSV files with the headings a college already uses, and shows every problem before anything is saved.
- **Respects the university's rules**: two campuses with travel time, an 8-hour day, at most 3 hours of continuous teaching, double-period labs, joint classes under different course codes, parallel electives, and enough seats for every student.
- **Optimises**: few idle hours for students and teachers, even days, no subject twice a day, few campus changes, preferred hours, well-filled rooms. The university sets how important each one is.
- **Explains**: if no timetable is possible, it says which data or rule is responsible. When you move a class, every slot that does not work says why.
- **Publishes** versions that can be corrected, restored, printed and downloaded as Excel or a calendar.
- **Answers daily questions**: who is free now, when can these people meet, how many classes were held in LT202 this semester, which rooms stand empty.
- **Compares methods** on your own data: the proposed hybrid, exact CP-SAT, simulated annealing, a genetic algorithm and a greedy method, all with the same rules, scoring and time.

## Start

With Docker:

```bash
cp deploy/.env.example .env      # fill in the passwords
docker compose up -d --build     # then open http://localhost:8080
```

On a laptop, with Python 3.13 and Node.js 20.9 or later:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:ADMIN_EMAIL="you@example.edu"; $env:ADMIN_PASSWORD="choose-a-password"
uvicorn app.main:app --port 8000
```

```powershell
cd optisched
npm install
npm run dev                      # then open http://localhost:3000
```

Sign in, open **Academic data → Import** and choose **Load demo university**. Then **Timetable → Generate**.

All settings, Clerk sign-in, the Neon database and upgrades are described in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Documentation

| | |
|---|---|
| [User guide](docs/USER_GUIDE.md) | For the timetable office, faculty and students |
| [Constraints](docs/CONSTRAINTS.md) | Every rule, its default and its weight |
| [Scheduling methods](docs/ALGORITHM.md) | Baselines, proposed method, pseudocode, parameters |
| [Experiments](docs/EXPERIMENTS.md) | Results, how to repeat them, limitations |
| [Architecture](docs/ARCHITECTURE.md) | Modules, database, how a timetable is made |
| [Testing](docs/TESTING.md) | Which test covers which rule |
| [Installation](docs/DEPLOYMENT.md) | Docker, laptop, settings, upgrades, backup |
| [Work plan](docs/WORK_PLAN.md) | Where each item of the project plan is implemented |

## Project layout

```text
backend/
  app/scheduling/     the engine: constraints, baselines, exact model, proposed method
  app/services/       import, validation, editing, publishing, reports, exports
  app/api/            REST endpoints
  app/models/         database tables
  scripts/            demo dataset, benchmark
  tests/              constraint, product, security and database tests
optisched/            web app for administrators, faculty and students
Sample_Dataset/       synthetic data; no real university records
deploy/               server configuration
docs/                 documentation and experiment results
```

## Tests

```powershell
cd backend
python -m unittest discover -s tests

cd ..\optisched
npm run lint
npx tsc --noEmit
npm run build
```

If `npm run build` fails on Windows with a `TurbopackInternalError`, use `npx next build --webpack`.

## Status

| Phase | Scope | Status |
|---|---|---|
| 1 | Records, roles, first CP-SAT timetable | Done |
| 2 | Capacity, availability, publishing | Done |
| 3 | University rules, proposed method, baselines, comparison | Done |
| 4 | Manual changes, reports, Excel import and export, accounts, installation | Done |
| 5 | Import of the real Alliance University dataset, trial with the timetable office | Next |

## Project

Alliance University, Bengaluru, batch ASAC-CP-043: Gokul S, Sakthi B, Nithish S, Yeshwanth R. Mentor: Dr. Gokul Rajan V.
