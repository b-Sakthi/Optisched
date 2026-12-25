"""Downloads: timetables as Excel and calendar files, reports as Excel or CSV."""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.schemas.timetable import VALID_DAYS
from app.services.grid import to_minutes
from app.services.published import physical_classes

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEAD = PatternFill("solid", fgColor="1E293B")
LAB = PatternFill("solid", fgColor="DCFCE7")
THEORY = PatternFill("solid", fgColor="E0E7FF")
LINE = Border(*(Side(style="thin", color="CBD5E1"),) * 4)


def download(content: bytes | str, filename: str, media_type: str) -> Response:
    safe = re.sub(r"[^\w.\- ]+", "_", filename)
    return Response(
        content=content, media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{safe}"'},
    )


def _sheet_name(name: str, used: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\']", "-", str(name)).strip()[:28] or "Sheet"
    candidate, n = base, 2
    while candidate.lower() in used:
        candidate, n = f"{base[:25]} {n}", n + 1
    used.add(candidate.lower())
    return candidate


def _cell(value):
    """Text that starts like a formula is stored as text, never as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t"):
        return "'" + value
    return value


def _grid_sheet(ws, title: str, subtitle: str, rows: list[dict], lines) -> None:
    days = [d for d in VALID_DAYS if any(r["day"] == d for r in rows)] or VALID_DAYS[:5]
    times = sorted({(to_minutes(r["start_time"]), to_minutes(r["end_time"]), r["start_time"], r["end_time"])
                    for r in rows})
    ws["A1"], ws["A2"] = _cell(title), _cell(subtitle)
    ws["A1"].font, ws["A2"].font = Font(bold=True, size=14), Font(color="64748B")
    for c, text in enumerate(["Time", *days], start=1):
        cell = ws.cell(4, c, text)
        cell.font, cell.fill, cell.border = Font(bold=True, color="FFFFFF"), HEAD, LINE
        cell.alignment = Alignment(horizontal="center")
    at = defaultdict(list)
    for r in rows:
        at[(r["day"], r["start_time"], r["end_time"])].append(r)
    for i, (_, _, start, end) in enumerate(times, start=5):
        ws.cell(i, 1, f"{start} - {end}").border = LINE
        ws.cell(i, 1).alignment = Alignment(vertical="center")
        tallest = 1
        for c, day in enumerate(days, start=2):
            here = at.get((day, start, end), [])
            cell = ws.cell(i, c, _cell("\n".join(lines(r) for r in here)))
            cell.border = LINE
            cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            if here:
                cell.fill = LAB if here[0]["room_type"] == "lab" else THEORY
                tallest = max(tallest, sum(lines(r).count("\n") + 1 for r in here))
        ws.row_dimensions[i].height = max(30, 15 * tallest + 4)
    ws.column_dimensions["A"].width = 15
    for c in range(2, len(days) + 2):
        ws.column_dimensions[get_column_letter(c)].width = 25
    ws.freeze_panes = "B5"
    ws.page_setup.orientation, ws.page_setup.paperSize = "landscape", 9
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True


VIEWS = {
    "section": ("class_id", "class_name",
                lambda r: f"{r['subject_code']}\n{r['faculty_name']}\n{r['room_name']}"),
    "faculty": ("faculty_id", "faculty_name",
                lambda r: f"{r['subject_code']}\n{r['class_name']}\n{r['room_name']}"),
    "room": ("room_id", "room_name",
             lambda r: f"{r['subject_code']}\n{r['class_name']}\n{r['faculty_name']}"),
}


def timetable_workbook(rows: list[dict], title: str, views=("section", "faculty", "room")) -> bytes:
    """One ready-to-print sheet per section, faculty member and room, plus the full list."""
    book, used = Workbook(), set()
    ws = book.active
    ws.title = _sheet_name("All classes", used)
    columns = [("Day", "day"), ("Period", "period"), ("From", "start_time"), ("To", "end_time"),
               ("Section", "class_name"), ("Department", "department"), ("Semester", "semester"),
               ("Code", "subject_code"), ("Subject", "subject_name"), ("Faculty", "faculty_name"),
               ("Room", "room_name"), ("Campus", "campus"), ("Joint class", "combined_group"),
               ("Elective basket", "elective_basket")]
    _table(ws, [c[0] for c in columns], [[r.get(k) for _, k in columns] for r in rows])
    for view in views:
        key, label, lines = VIEWS[view]
        groups = defaultdict(list)
        for r in rows:
            groups[(str(r[label]), r[key])].append(r)
        for (name, _), items in sorted(groups.items()):
            if view != "section":
                items = _merge_joint(items)
            sheet = book.create_sheet(_sheet_name(name, used))
            _grid_sheet(sheet, name, f"{title} · {len(items)} periods a week", items, lines)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _merge_joint(rows: list[dict]) -> list[dict]:
    """For faculty and rooms a joint class is one class with several sections."""
    names = defaultdict(list)
    for r in rows:
        names[(r["day"], r["start_time"], r["room_id"], r["faculty_id"])].append(r["class_name"])
    return [
        {**r, "class_name": ", ".join(sorted(set(names[(r["day"], r["start_time"], r["room_id"], r["faculty_id"])])))}
        for r in physical_classes(rows)
    ]


def _table(ws, headers: list[str], rows: list[list]) -> None:
    ws.append(headers)
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), HEAD
    for row in rows:
        ws.append([_cell(v) for v in row])
    for i, header in enumerate(headers, start=1):
        longest = max([len(str(header)), *(len(str(r[i - 1] or "")) for r in rows[:500])])
        ws.column_dimensions[get_column_letter(i)].width = min(44, longest + 3)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def table_response(headers: list[str], rows: list[list], filename: str, format: str) -> Response:
    if format == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(headers)
        writer.writerows([[_cell(v) for v in row] for row in rows])
        return download("\ufeff" + out.getvalue(), f"{filename}.csv", "text/csv; charset=utf-8")
    book = Workbook()
    _table(book.active, headers, rows)
    out = io.BytesIO()
    book.save(out)
    return download(out.getvalue(), f"{filename}.xlsx", XLSX)


# ---------------------------------------------------------------------- calendar
def calendar(rows: list[dict], name: str, start: date, end: date, holidays: list[str]) -> str:
    """An .ics file with weekly classes, for Google Calendar, Outlook and phones."""
    def esc(text):
        return str(text or "").replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")

    def fold(line):
        """Lines may be at most 75 bytes long (RFC 5545)."""
        parts, data = [], line.encode()
        while len(data) > 73:
            cut = 73
            while data[cut] & 0xC0 == 0x80:
                cut -= 1
            parts.append(data[:cut].decode())
            data = data[cut:]
        return "\r\n ".join([*parts, data.decode()])

    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//OptiSched//Timetable//EN", "CALSCALE:GREGORIAN",
           f"X-WR-CALNAME:{esc(name)}", "X-WR-TIMEZONE:Asia/Kolkata",
           "BEGIN:VTIMEZONE", "TZID:Asia/Kolkata", "BEGIN:STANDARD", "DTSTART:19700101T000000",
           "TZOFFSETFROM:+0530", "TZOFFSETTO:+0530", "TZNAME:IST", "END:STANDARD", "END:VTIMEZONE"]
    for i, r in enumerate(rows):
        weekday = VALID_DAYS.index(r["day"])
        first = start + timedelta(days=(weekday - start.weekday()) % 7)
        if first > end:
            continue
        begins, ends = r["start_time"].replace(":", ""), r["end_time"].replace(":", "")
        off = [d for d in holidays if date.fromisoformat(d).weekday() == weekday and first <= date.fromisoformat(d) <= end]
        out += [
            "BEGIN:VEVENT",
            f"UID:{r['class_id']}-{r['subject_id']}-{r['day'][:2]}{begins}-{i}@optisched",
            f"DTSTAMP:{stamp}",
            f"DTSTART;TZID=Asia/Kolkata:{first:%Y%m%d}T{begins}00",
            f"DTEND;TZID=Asia/Kolkata:{first:%Y%m%d}T{ends}00",
            f"RRULE:FREQ=WEEKLY;UNTIL={end:%Y%m%d}T182959Z",
            *(f"EXDATE;TZID=Asia/Kolkata:{d.replace('-', '')}T{begins}00" for d in off),
            f"SUMMARY:{esc(r['subject_code'] + ' ' + r['subject_name'])}",
            f"LOCATION:{esc(', '.join(filter(None, [r['room_name'], r.get('building'), r.get('campus')])))}",
            f"DESCRIPTION:{esc(r['class_name'] + ' with ' + r['faculty_name'])}",
            "END:VEVENT",
        ]
    out.append("END:VCALENDAR")
    return "\r\n".join(map(fold, out)) + "\r\n"
