# Constraint specification

A period is one teaching slot. A session is one meeting of a course: one period, or several in a row for a lab. Every definition below lives in one file, `backend/app/scheduling/evaluate.py`.

## Hard constraints

A timetable that breaks one of these is never saved as valid and cannot be published.

| # | Rule | Default | Change it in |
|---|---|---|---|
| H1 | A section, teacher or room is in one place at a time, compared by clock time | always | – |
| H2 | Every required weekly period is scheduled | always | Weekly requirements |
| H3 | The room has a seat for every student. 60 students never get a 50-seat room; joint classes add up | always | Rooms, Sections |
| H4 | Labs are in lab rooms, theory is not | always | Rooms |
| H5 | The teacher is qualified, if qualifications are recorded for the subject | always | Qualifications |
| H6 | The teacher is not in an unavailable hour | always | Availability |
| H7 | First to last class of a person's day is at most 8 hours, inside the 08:00 to 18:00 window | 8 h | Scheduling rules |
| H8 | A teacher has at most 3 hours of teaching without a rest of 30 minutes | 3 h, 30 min | Scheduling rules |
| H9 | A person changing campus has at least 30 minutes | 30 min | Scheduling rules |
| H10 | A teacher's own limit of periods per day | none | Faculty |
| H11 | A lab runs in consecutive periods. It may continue after a tea break but not after lunch | 2 periods | Scheduling rules, or per course |
| H12 | A joint class has one time, room and teacher for all its sections, also when the course codes differ (EVS306 and EVS406) | per course | Weekly requirements |
| H13 | Electives of one basket run at the same time | per course | Weekly requirements |
| H14 | Classes published for other sections are not disturbed | on | Generate |

H7 is checked for students as well as faculty. H8 counts the length of the classes, and a gap of 30 minutes or more starts a new count; the 15-minute tea break in the demo data therefore does not.

Weekly limits of a teacher are checked before generation, because the total comes from the requirements and no timetable can change it.

## Soft constraints

The penalty of a timetable is the sum of count × weight. Lower is better.

| Term | What is counted | Weight |
|---|---|---|
| Idle periods for students | Free teaching periods between the first and last class of a day | 10 |
| Same subject twice in a day | Extra sessions of one subject on a day. A double-period lab is one session | 10 |
| Uneven days for students | Periods above an even share of the week | 5 |
| Campus changes | Extra campuses in one person's day | 5 |
| Outside preferred hours | Sessions outside the hours a teacher prefers | 5 |
| Idle periods for faculty | As for students | 3 |
| Uneven days for faculty | As for students | 3 |
| Late sessions | Sessions that end after 17:00 | 3 |
| Oversized rooms | 0 to 3 per session, by how empty the room is | 1 |

The weights are a starting point chosen by the project team. The university should set its own in **Scheduling rules**; nothing needs to be programmed.

As one formula, with the hard violations *h* and soft counts *s* of a timetable *T*:

```
minimise  F(T) = 10000 · Σ h(T) + Σ weight · s(T)
```
