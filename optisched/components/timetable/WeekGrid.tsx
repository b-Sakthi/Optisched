"use client";

import { ArrowDownToLine, FlaskConical, Layers, Users } from "lucide-react";
import { useMemo, useState } from "react";
import { buildSessions, DAYS, type Session, timeRows, todayName, type View } from "@/lib/timetable";
import type { ApiScheduleEntry, MoveOption } from "@/lib/types";
import { cn, toMinutes } from "@/lib/utils";

type Props = {
  rows: ApiScheduleEntry[];
  view: View;
  /** Every period that exists in the week, so free periods are shown too. */
  periods?: { start_time: string; end_time: string }[];
  days?: string[];
  onSelect?: (session: Session) => void;
  selectedKey?: string | null;
  /** While a class is being moved: what is possible at each time. */
  moveOptions?: MoveOption[] | null;
  onMove?: (option: MoveOption) => void;
  caption: string;
};

export function WeekGrid({ rows, view, periods, days, onSelect, selectedKey, moveOptions, onMove, caption }: Props) {
  const sessions = useMemo(() => buildSessions(rows, view), [rows, view]);
  const weekDays = useMemo(() => {
    const used = new Set([...(days ?? []), ...rows.map((r) => r.day)]);
    const list = DAYS.filter((d) => used.has(d));
    return list.length ? list : DAYS.slice(0, 5);
  }, [rows, days]);
  const times = useMemo(
    () => timeRows([...(periods ?? []), ...rows]),
    [rows, periods],
  );

  if (times.length === 0) return null;
  const moving = Boolean(moveOptions);

  return (
    <>
      <div className={cn("overflow-x-auto", !moving && "hidden sm:block print:block")}>
        <table className="w-full min-w-[860px] table-fixed border-collapse text-sm">
          <caption className="sr-only">{caption}</caption>
          <colgroup>
            <col className="w-[92px]" />
          </colgroup>
          <thead>
            <tr>
              <th scope="col" className="border-b border-slate-200 px-3 py-2.5 text-left text-xs font-medium text-slate-600">
                Time
              </th>
              {weekDays.map((day) => (
                <th
                  key={day}
                  scope="col"
                  className="border-b border-l border-slate-200 px-3 py-2.5 text-left text-sm font-semibold text-slate-900"
                >
                  {day}
                  {day === todayName() && (
                    <span className="no-print ml-2 rounded-sm bg-slate-900 px-1.5 py-0.5 text-[11px] font-medium text-white">
                      Today
                    </span>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <GridBody {...{ times, weekDays, sessions, view, onSelect, selectedKey, moveOptions, onMove }} />
          </tbody>
        </table>
      </div>
      {!moving && <Agenda days={weekDays} sessions={sessions} view={view} onSelect={onSelect} />}
    </>
  );
}

function GridBody({ times, weekDays, sessions, view, onSelect, selectedKey, moveOptions, onMove }: {
  times: ReturnType<typeof timeRows>;
  weekDays: string[];
  sessions: Session[];
} & Pick<Props, "view" | "onSelect" | "selectedKey" | "moveOptions" | "onMove">) {
  const covered = new Set<string>();
  const output: React.ReactNode[] = [];

  times.forEach((time, index) => {
    const cells = weekDays.map((day) => {
      const cellKey = `${day}|${index}`;
      if (covered.has(cellKey)) return null;
      if (moveOptions) {
        const option = moveOptions.find((o) => o.day === day && o.start_time === time.start);
        return (
          <td key={day} className="h-[74px] border-l border-t border-slate-200 p-1 align-top">
            {option && <MoveCell option={option} onMove={onMove} />}
          </td>
        );
      }
      const here = sessions.filter((s) => s.day === day && s.start === time.start);
      const end = Math.max(0, ...here.map((s) => toMinutes(s.end)));
      let span = 1;
      for (let i = index + 1; i < times.length && toMinutes(times[i].start) < end; i++) {
        if (sessions.some((s) => s.day === day && s.start === times[i].start)) break;
        covered.add(`${day}|${i}`);
        span += times[i - 1].gapAfter >= 10 ? 2 : 1; // the break row in between is spanned too
      }
      return (
        <td key={day} rowSpan={span} className="h-[74px] border-l border-t border-slate-200 p-1 align-top">
          <div className="flex h-full flex-col gap-1">
            {here.map((s) => (
              <SessionCard key={s.id} session={s} view={view} onSelect={onSelect} selected={s.sessionKey === selectedKey} />
            ))}
          </div>
        </td>
      );
    });
    output.push(
      <tr key={`${time.start}-${time.end}`}>
        <th scope="row" className="border-t border-slate-200 px-3 py-2 text-left align-top font-normal">
          <span className="block text-sm font-medium text-slate-900 tabular-nums">{time.start}</span>
          <span className="block text-xs text-slate-600 tabular-nums">{time.end}</span>
        </th>
        {cells}
      </tr>,
    );
    if (time.gapAfter >= 10) {
      output.push(
        <tr key={`gap-${time.end}`} className="bg-slate-50">
          <td className="border-t border-slate-200 px-3 py-1 text-xs text-slate-600 tabular-nums">{time.end}</td>
          {weekDays.map((day) =>
            covered.has(`${day}|${index + 1}`) ? null : (
              <td key={day} className="border-t border-slate-200 px-3 py-1 text-xs text-slate-600">
                {time.gapAfter >= 40 ? "Lunch" : "Break"}
              </td>
            ),
          )}
        </tr>,
      );
    }
  });
  return output;
}

function lines(session: Session, view: View): [string, string] {
  const sections = session.sections.length > 3
    ? `${session.sections.slice(0, 2).join(", ")} +${session.sections.length - 2} more`
    : session.sections.join(", ");
  if (view === "section") return [session.faculty, session.room];
  if (view === "faculty") return [sections, session.room];
  return [sections, session.faculty];
}

function SessionCard({ session, view, onSelect, selected }: {
  session: Session;
  view: View;
  onSelect?: (session: Session) => void;
  selected?: boolean;
}) {
  const [second, third] = lines(session, view);
  const Tag = onSelect ? "button" : "div";
  return (
    <Tag
      {...(onSelect ? { type: "button" as const, onClick: () => onSelect(session) } : {})}
      className={cn(
        "block w-full flex-1 rounded border px-2 py-1.5 text-left leading-snug",
        session.isLab
          ? "border-emerald-200 bg-emerald-50 text-emerald-950"
          : "border-indigo-200/80 bg-indigo-50/60 text-slate-900",
        onSelect && "hover:border-slate-500",
        selected && "border-slate-900 ring-1 ring-slate-900",
      )}
    >
      <span className="flex items-center gap-1.5 text-sm font-semibold">
        <span className="truncate">{session.codes.join(" / ")}</span>
        {session.isLab && <FlaskConical className="h-3.5 w-3.5 shrink-0" aria-label="Lab" />}
        {session.isJoint && <Users className="h-3.5 w-3.5 shrink-0" aria-label="Joint class" />}
        {session.basket && <Layers className="h-3.5 w-3.5 shrink-0" aria-label="Elective" />}
      </span>
      <span className="line-clamp-2 text-xs text-slate-700" title={session.subject}>{session.subject}</span>
      <span className="block truncate text-xs text-slate-600" title={`${second} · ${third}`}>
        {second} · <span className="font-medium text-slate-800">{third}</span>
      </span>
    </Tag>
  );
}

function MoveCell({ option, onMove }: { option: MoveOption; onMove?: (option: MoveOption) => void }) {
  if (option.is_current) {
    return (
      <div className="flex h-full min-h-16 items-center justify-center rounded border border-slate-900 bg-slate-900 px-2 text-center text-xs font-medium text-white">
        Now here
      </div>
    );
  }
  if (option.allowed) {
    return (
      <button
        type="button"
        onClick={() => onMove?.(option)}
        className="flex h-full min-h-16 w-full flex-col items-center justify-center gap-0.5 rounded border border-emerald-500 bg-emerald-50 px-2 text-emerald-950 hover:bg-emerald-100"
      >
        <span className="inline-flex items-center gap-1 text-sm font-semibold">
          <ArrowDownToLine className="h-3.5 w-3.5" aria-hidden /> Move here
        </span>
        <span className="text-xs">{option.rooms.join(", ")}</span>
      </button>
    );
  }
  return (
    <div
      className="h-full min-h-16 rounded bg-slate-100 px-2 py-1.5 text-xs leading-snug text-slate-600"
      title={option.reasons.join("\n")}
    >
      <span className="line-clamp-3">{option.reasons[0]}</span>
    </div>
  );
}

/** Phones: one day at a time. */
function Agenda({ days, sessions, view, onSelect }: {
  days: string[];
  sessions: Session[];
  view: View;
  onSelect?: (session: Session) => void;
}) {
  const [day, setDay] = useState(() => (days.includes(todayName()) ? todayName() : days[0]));
  const active = days.includes(day) ? day : days[0];
  const list = sessions
    .filter((s) => s.day === active)
    .sort((a, b) => toMinutes(a.start) - toMinutes(b.start));
  return (
    <div className="sm:hidden print:hidden">
      <div role="tablist" aria-label="Day" className="flex gap-1 overflow-x-auto border-b border-slate-200 p-2">
        {days.map((d) => (
          <button
            key={d}
            type="button"
            role="tab"
            aria-selected={d === active}
            onClick={() => setDay(d)}
            className={cn(
              "h-10 min-w-12 flex-1 rounded-md px-3 text-sm font-medium",
              d === active ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100",
            )}
          >
            {d.slice(0, 3)}
          </button>
        ))}
      </div>
      <ul className="divide-y divide-slate-100">
        {list.map((s) => (
          <li key={s.id} className="flex gap-3 px-4 py-3">
            <div className="w-12 shrink-0 text-sm tabular-nums">
              <span className="block font-medium text-slate-900">{s.start}</span>
              <span className="block text-slate-600">{s.end}</span>
            </div>
            <div className="min-w-0 flex-1">
              <SessionCard session={s} view={view} onSelect={onSelect} />
            </div>
          </li>
        ))}
        {list.length === 0 && <li className="px-4 py-10 text-center text-sm text-slate-600">No classes on {active}.</li>}
      </ul>
    </div>
  );
}
