import type { ApiScheduleEntry } from "./types";
import { toMinutes } from "./utils";

export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export type View = "section" | "faculty" | "room";

/** One class as a person sees it: consecutive periods and joint sections merged. */
export type Session = {
  id: string;
  sessionKey: string;
  day: string;
  start: string;
  end: string;
  codes: string[];
  subject: string;
  sections: string[];
  faculty: string;
  room: string;
  campus: string | null;
  isLab: boolean;
  isJoint: boolean;
  basket: string | null;
  rows: ApiScheduleEntry[];
};

export function buildSessions(rows: ApiScheduleEntry[], view: View): Session[] {
  const groups = new Map<string, ApiScheduleEntry[]>();
  for (const row of rows) {
    // For a teacher or a room, a joint class is one class with several sections.
    const joint = view !== "section" && row.combined_group;
    const base = joint
      ? `${row.combined_group}|${row.faculty_id}|${row.room_id}`
      : `${row.class_id}|${row.subject_id}|${row.faculty_id}|${row.room_id}`;
    const key = `${row.day}|${base}`;
    groups.set(key, [...(groups.get(key) ?? []), row]);
  }
  const sessions: Session[] = [];
  for (const [key, group] of groups) {
    group.sort((a, b) => toMinutes(a.start_time) - toMinutes(b.start_time));
    let run: ApiScheduleEntry[] = [];
    const flush = () => {
      if (run.length === 0) return;
      const first = run[0];
      const last = run[run.length - 1];
      sessions.push({
        id: `${key}|${first.start_time}`,
        sessionKey: first.session_key ?? "",
        day: first.day,
        start: first.start_time,
        end: last.end_time,
        codes: [...new Set(run.map((r) => r.subject_code))],
        subject: first.subject_name,
        sections: [...new Set(run.map((r) => r.class_name))].sort(),
        faculty: first.faculty_name,
        room: first.room_name,
        campus: first.campus ?? null,
        isLab: first.room_type === "lab",
        isJoint: Boolean(first.combined_group) && !first.elective_basket,
        basket: first.elective_basket ?? null,
        rows: run,
      });
      run = [];
    };
    for (const row of group) {
      const previous = run[run.length - 1];
      const sameBlock =
        !previous ||
        previous.start_time === row.start_time ||
        blockId(previous) === blockId(row);
      if (!sameBlock) flush();
      run.push(row);
    }
    flush();
  }
  return sessions;
}

/** Periods of one lab block share the part of the session key after the course number. */
function blockId(row: ApiScheduleEntry) {
  return row.session_key ? row.session_key.split("-").slice(1).join("-") : row.start_time;
}

export type TimeRow = { start: string; end: string; gapAfter: number };

export function timeRows(slots: { start_time: string; end_time: string }[]): TimeRow[] {
  const unique = new Map(slots.map((s) => [`${s.start_time}-${s.end_time}`, s]));
  const sorted = [...unique.values()].sort(
    (a, b) => toMinutes(a.start_time) - toMinutes(b.start_time) || toMinutes(a.end_time) - toMinutes(b.end_time),
  );
  return sorted.map((s, i) => ({
    start: s.start_time,
    end: s.end_time,
    gapAfter: i + 1 < sorted.length ? toMinutes(sorted[i + 1].start_time) - toMinutes(s.end_time) : 0,
  }));
}

export function todayName(date = new Date()): string {
  return DAYS[(date.getDay() + 6) % 7];
}

export function friendlyDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso.length === 10 ? `${iso}T00:00:00` : /Z|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}
