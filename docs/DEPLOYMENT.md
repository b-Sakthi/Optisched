# Installation and operation

## On one server with Docker

```bash
cp deploy/.env.example .env      # then fill in the passwords
docker compose up -d --build
```

Open `http://localhost:8080` and sign in with `ADMIN_EMAIL` and `ADMIN_PASSWORD`. This starts the database (MariaDB, MySQL-compatible), the API, the web app and one public address in front of them.

For real use, put HTTPS in front of port 8080, for example with the university's existing web server, and let it send the `X-Forwarded-Proto` header.

## On a laptop, without Docker

Needs Python 3.13 and Node.js 20.9 or later. Without any configuration the backend uses a local SQLite file and email and password sign-in.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:ADMIN_EMAIL="you@example.edu"; $env:ADMIN_PASSWORD="choose-a-password"
uvicorn app.main:app --port 8000
```

In a second terminal:

```powershell
cd optisched
npm install
npm run dev
```

Open `http://localhost:3000`.

## Settings

Backend, in `backend/.env`:

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | `mysql://…`, `postgresql://…` or `sqlite:///…`. Empty: local SQLite file |
| `AUTH_MODE` | `clerk`, `local` or `both`. Empty: `clerk` if a Clerk key is set, otherwise `local` |
| `AUTH_SECRET` | Signs local sessions. 32 characters or more; without it everyone signs in again after a restart |
| `CLERK_SECRET_KEY` | Only for Clerk |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `ADMIN_NAME` | First administrator, created if the account does not exist |
| `ADMIN_EMAILS`, `FACULTY_EMAILS` | Comma-separated exact addresses that get a role when they sign in with Clerk |
| `CORS_ORIGINS` | Addresses of the web app, if it is on another host than the API |
| `TIMEZONE` | For "who is free now". Default `Asia/Kolkata` |
| `AUTO_MIGRATE` | `0` stops the automatic addition of new tables and columns at start |

Web app, in `optisched/.env.local`:

| Variable | Meaning |
|---|---|
| `NEXT_PUBLIC_OPTISCHED_API_URL` | Address of the API as the browser sees it |
| `OPTISCHED_API_URL` | Address of the API as the web server sees it, if different |
| `NEXT_PUBLIC_AUTH_MODE` | `clerk` or `local`. Must match the backend |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY` | Only for Clerk |

## Upgrading an existing database

New tables and columns are added when the API starts. Existing data is not changed. To see the changes first:

```powershell
cd backend
python migrate_phase4_engine.py --dry-run
```

Back up the database before upgrading. With Docker:

```bash
docker compose exec db sh -c 'mariadb-dump -u optisched -p"$MARIADB_PASSWORD" optisched' > backup.sql
```

## Operating notes

- Run the API as **one** process. Running jobs and the count of failed sign-ins are kept in its memory. Generation uses all CPU cores.
- A running generation is lost when the API restarts. Saved drafts and published timetables are not.
- Published timetables are versions. Nothing is overwritten, so the database grows slowly with every publication.
