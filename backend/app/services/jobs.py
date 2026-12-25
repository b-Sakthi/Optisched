"""Background runs with live progress.

Generating a whole university can take a minute. The browser starts a job, polls its
progress and can stop it early and keep the best timetable found so far. Jobs live in the
memory of the API process, so run a single API process (see docs/DEPLOYMENT.md).
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from fastapi import HTTPException

from app.db.session import SessionLocal
from app.models import TimetableDraft
from app.scheduling import evaluate
from app.schemas.timetable import TimetableGenerateRequest
from app.scheduling.engine import ALGORITHMS
from app.services.timetable_service import (
    build_problem,
    build_response,
    reject_unsolved,
    run_solver,
)

log = logging.getLogger("optisched.jobs")
KEEP_SECONDS = 3600


@dataclass
class Job:
    id: str
    kind: str
    owner: str | None
    budget_seconds: float
    status: str = "queued"  # queued | running | done | failed
    phase: str = "Waiting to start"
    created: float = field(default_factory=time.time)
    started: float | None = None
    finished: float | None = None
    hard: int | None = None
    soft: int | None = None
    history: list[tuple[float, int, int]] = field(default_factory=list)
    result: dict | None = None
    error: str | None = None
    stop: threading.Event = field(default_factory=threading.Event)

    def progress(self, elapsed: float, hard: int, soft: int) -> bool:
        if (hard, soft) != (self.hard, self.soft):
            self.hard, self.soft = hard, soft
            self.history.append((round(elapsed, 2), hard, soft))
        return self.stop.is_set()

    def view(self) -> dict:
        now = self.finished or time.time()
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "phase": self.phase,
            "elapsed_seconds": round(now - self.started, 1) if self.started else 0,
            "budget_seconds": self.budget_seconds,
            "hard_violations": self.hard,
            "soft_penalty": self.soft,
            "history": self.history[-200:],
            "result": self.result if self.status == "done" else None,
            "error": self.error,
        }


_jobs: dict[str, Job] = {}
_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="optisched-job")


def get(job_id: str) -> Job:
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(404, detail="This run is no longer available. Start it again.")
    return job


def _start(job: Job, work) -> Job:
    with _lock:
        for old in [j for j in _jobs.values() if j.finished and time.time() - j.finished > KEEP_SECONDS]:
            del _jobs[old.id]
        waiting = sum(j.status in ("queued", "running") for j in _jobs.values())
        if waiting >= 5:
            raise HTTPException(429, detail="Several runs are already waiting. Try again in a minute.")
        _jobs[job.id] = job

    def run():
        job.status, job.started = "running", time.time()
        try:
            job.result = work(job)
            job.status, job.phase = "done", "Finished"
        except HTTPException as exc:
            job.status, job.error = "failed", str(exc.detail)
        except Exception:
            log.exception("Job %s failed", job.id)
            job.status = "failed"
            job.error = "The run stopped because of an internal error. The details are in the server log."
        finally:
            job.finished = time.time()

    _pool.submit(run)
    return job


def scope_title(request: TimetableGenerateRequest, response: dict) -> str:
    if request.scope in ("class", "section"):
        return f"{response['schedule'][0]['class_name']} timetable"
    if request.scope == "semester":
        return f"{request.department} semester {request.semester}"
    if request.scope == "department":
        return f"{request.department} department"
    return "Whole university"


def start_generate(request: TimetableGenerateRequest, owner: str | None) -> Job:
    # Build here so mistakes in the data are reported at once instead of inside the job.
    with SessionLocal() as db:
        built = build_problem(db, request)
        db.expunge_all()

    def work(job: Job) -> dict:
        job.phase = "Searching for the best timetable"
        solution = run_solver(
            built, request.algorithm, request.max_time_seconds, request.seed, job.progress
        )
        job.phase = "Checking the result"
        reject_unsolved(built, solution, request.max_time_seconds)
        response = build_response(built, solution, request)
        with SessionLocal() as db:
            draft = TimetableDraft(
                title=scope_title(request, response), payload=response, created_by=owner
            )
            db.add(draft)
            db.commit()
            response["draft_id"], response["title"] = draft.id, draft.title
        return response

    return _start(Job(uuid.uuid4().hex, "generate", owner, request.max_time_seconds), work)


def start_compare(
    request: TimetableGenerateRequest, algorithms: list[str], runs: int, owner: str | None
) -> Job:
    with SessionLocal() as db:
        built = build_problem(db, request)
        db.expunge_all()
    budget = request.max_time_seconds * runs * sum(a != "greedy" for a in algorithms)

    def work(job: Job) -> dict:
        rows = []
        for algorithm in algorithms:
            for run in range(1 if algorithm == "greedy" else runs):
                if job.stop.is_set():
                    break
                job.phase = f"{ALGORITHMS[algorithm]['name']}, run {run + 1}"
                job.hard = job.soft = None
                solution = run_solver(
                    built, algorithm, request.max_time_seconds, request.seed + run, job.progress
                )
                score = evaluate(built.problem, solution.assignment)
                legal = next((t for t, hard, _ in solution.history if hard == 0), None)
                rows.append({
                    "algorithm": algorithm,
                    "name": ALGORITHMS[algorithm]["name"],
                    "run": run + 1,
                    "status": solution.status,
                    "hard_violations": score["hard_violations"],
                    "soft_penalty": score["soft_penalty"],
                    "seconds": round(solution.seconds, 2),
                    "seconds_to_legal": round(legal, 2) if legal is not None else None,
                    "iterations": solution.iterations,
                    "history": [(round(t, 2), h, s) for t, h, s in solution.history][-150:],
                })
        return {
            "sessions": len(built.problem.events),
            "sections": len(built.sections),
            "faculty": sum(p.kind == "faculty" for p in built.problem.persons),
            "rooms": len(built.rooms),
            "seconds_per_run": request.max_time_seconds,
            "runs": rows,
        }

    return _start(Job(uuid.uuid4().hex, "compare", owner, budget), work)
