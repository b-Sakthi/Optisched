"""Request schemas for timing grids and timetable generation."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

VALID_DAYS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


class TimeSlot(BaseModel):
    name: str
    start_time: str
    end_time: str


class BreakItem(BaseModel):
    name: str
    start_time: str
    end_time: str
    duration: int | None = None
    is_lunch: bool = False


class DaySchedule(BaseModel):
    day: str
    is_half_day: bool = False
    slots: list[TimeSlot] = Field(min_length=1, max_length=12)


class TimetableConfigSave(BaseModel):
    department: str | None = None
    days: list[DaySchedule] = Field(min_length=1, max_length=7)
    working_hours_start: str | None = None
    working_hours_end: str | None = None
    period_duration: int | None = Field(default=None, ge=15, le=180)
    transition_duration: int | None = Field(default=None, ge=0, le=60)
    breaks: list[BreakItem] | None = None
    lunch_break: BreakItem | None = None
    is_active: bool = True


Scope = Literal["class", "section", "semester", "department", "university"]
Algorithm = Literal["auto", "hybrid", "cpsat", "annealing", "genetic", "greedy"]


class TimetableGenerateRequest(BaseModel):
    scope: Scope = "class"
    class_id: int | None = None
    department: str | None = None
    semester: int | None = Field(default=None, ge=1, le=8)
    days: list[DaySchedule] | None = None
    max_time_seconds: int = Field(default=10, ge=1, le=600)
    algorithm: Algorithm = "auto"
    seed: int = Field(default=1, ge=0, le=1_000_000)
    respect_published: bool = True


class TimetablePublishRequest(BaseModel):
    title: str
    # First day this version counts as in force. Used by the room history.
    effective_from: date | None = None
    scope: Scope = "class"
    class_id: int | None = None
    department: str | None = None
    semester: int | None = None
    working_hours: str = "09:00-16:00"
    solver_status: str = "optimal"
    solve_time_seconds: float | None = None
    sections_scheduled: int = 1
    weekly_sessions_scheduled: int = 0
    schedule: list[dict]
    validation: dict | None = None
    notes: list[str] | None = None
    algorithm: str | None = None
    quality: dict | None = None
