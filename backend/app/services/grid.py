"""Weekly timing grids: defaults, validation and time helpers."""

from datetime import datetime

from fastapi import HTTPException

from app.schemas.timetable import VALID_DAYS, BreakItem, DaySchedule, TimeSlot

# Default: 09:00-16:00. Five-minute transitions are between teaching periods.
# Break 1: 10:50-11:00. Lunch: 12:45-13:30. Break 2: 14:10-14:20.
# Friday is configured as a half-day example. Custom days can be supplied per request.
def make_default_day(day: str, half_day: bool = False) -> DaySchedule:
    slots = [
        TimeSlot(name="Period 1", start_time="09:00", end_time="09:50"),
        TimeSlot(name="Period 2", start_time="09:55", end_time="10:45"),
        TimeSlot(name="Period 3", start_time="11:00", end_time="11:50"),
        TimeSlot(name="Period 4", start_time="11:55", end_time="12:45"),
    ]
    if not half_day:
        slots.extend([
            TimeSlot(name="Period 5", start_time="13:30", end_time="14:05"),
            TimeSlot(name="Period 6", start_time="14:20", end_time="15:10"),
            TimeSlot(name="Period 7", start_time="15:15", end_time="16:00"),
        ])
    return DaySchedule(day=day, is_half_day=half_day, slots=slots)


DEFAULT_DAYS = [
    make_default_day("Monday"),
    make_default_day("Tuesday"),
    make_default_day("Wednesday"),
    make_default_day("Thursday"),
    make_default_day("Friday", half_day=True),
]

DEFAULT_BREAKS = [
    BreakItem(name="Short Break 1", start_time="10:50", end_time="11:00", duration=10, is_lunch=False),
    BreakItem(name="Short Break 2", start_time="14:10", end_time="14:20", duration=10, is_lunch=False),
]

DEFAULT_LUNCH = BreakItem(
    name="Lunch Break", start_time="12:45", end_time="13:30", duration=45, is_lunch=True
)


def to_minutes(value: str) -> int:
    try:
        parsed = datetime.strptime(value.strip(), "%H:%M")
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid time '{value}'. Use 24-hour HH:MM format.",
        ) from exc
    return parsed.hour * 60 + parsed.minute


def flatten_and_validate_days(
    days: list[DaySchedule],
    breaks: list[BreakItem] | None = None,
    lunch_break: BreakItem | None = None,
    transition_minutes: int | None = None,
) -> list[dict]:
    if not days:
        raise HTTPException(status_code=400, detail="At least one day is required.")
    seen_days = set()
    flattened = []

    # Validate break items if supplied
    validated_breaks = []
    all_breaks = list(breaks or [])
    if lunch_break:
        all_breaks.append(lunch_break)

    for idx_b, b in enumerate(all_breaks):
        b_name = b.name.strip() or "Break"
        b_start, b_end = to_minutes(b.start_time), to_minutes(b.end_time)
        if b_end <= b_start:
            raise HTTPException(
                status_code=400,
                detail=f"Break '{b_name}': end_time ({b.end_time}) must be after start_time ({b.start_time}).",
            )
        # Check against previously validated breaks to prevent overlapping breaks
        for prev_b in validated_breaks:
            if max(b_start, prev_b["start"]) < min(b_end, prev_b["end"]):
                raise HTTPException(
                    status_code=400,
                    detail=f"Break '{b_name}' ({b.start_time}–{b.end_time}) overlaps with break '{prev_b['name']}'.",
                )
        validated_breaks.append({
            "name": b_name,
            "start": b_start,
            "end": b_end,
            "is_lunch": b.is_lunch,
        })

    for day_index, day in enumerate(days):
        day_name = day.day.strip()
        if not day_name:
            raise HTTPException(status_code=400, detail="Day name cannot be empty.")
        matched_day = next((d for d in VALID_DAYS if d.lower() == day_name.lower()), None)
        if not matched_day:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid day '{day_name}'. Must be one of: {', '.join(VALID_DAYS)}.",
            )
        day_name = matched_day

        if day_name.lower() in seen_days:
            raise HTTPException(status_code=400, detail=f"Duplicate day: {day_name}.")
        seen_days.add(day_name.lower())

        if not day.slots:
            raise HTTPException(
                status_code=400,
                detail=f"Day {day_name} must have at least one period slot.",
            )

        previous_end = None
        for slot_index, slot in enumerate(day.slots):
            slot_name = slot.name.strip()
            if not slot_name:
                raise HTTPException(
                    status_code=400,
                    detail=f"{day_name} slot {slot_index + 1}: Slot name cannot be empty.",
                )
            start, end = to_minutes(slot.start_time), to_minutes(slot.end_time)
            if end <= start:
                raise HTTPException(
                    status_code=400,
                    detail=f"{day_name} {slot_name}: end_time ({slot.end_time}) must be after start_time ({slot.start_time}).",
                )
            # Periods on the same day cannot overlap
            if previous_end is not None and start < previous_end:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"{day_name} {slot_name} starts at {slot.start_time}, which overlaps "
                        f"with the previous period ending at {day.slots[slot_index - 1].end_time}."
                    ),
                )
            # Transition check if explicitly specified
            if (
                transition_minutes is not None
                and transition_minutes > 0
                and previous_end is not None
                and start < previous_end + transition_minutes
            ):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"{day_name} {slot_name} must start at least {transition_minutes} "
                        f"minutes after previous period ends."
                    ),
                )

            # Check no overlap with configured breaks/lunch
            for brk in validated_breaks:
                if max(start, brk["start"]) < min(end, brk["end"]):
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"{day_name} {slot_name} ({slot.start_time}–{slot.end_time}) "
                            f"overlaps with break '{brk['name']}'."
                        ),
                    )

            flattened.append({
                "day": day_name,
                "day_index": day_index,
                "slot_index": slot_index,
                "name": slot_name,
                "start_time": slot.start_time,
                "end_time": slot.end_time,
                "start_minute": start,
                "end_minute": end,
            })
            previous_end = end
    return flattened


def to_clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"
