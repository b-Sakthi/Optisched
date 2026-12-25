"use client";

import { CalendarPlus, Download, Printer } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { ClassDetails } from "@/components/admin/ClassPanel";
import { WeekGrid } from "@/components/timetable/WeekGrid";
import { Btn, Empty, Notice, Panel } from "@/components/ui/kit";
import { api, downloadFile } from "@/lib/api";
import { buildSessions, friendlyDate, type Session, todayName } from "@/lib/timetable";
import type { LiveTimetable } from "@/lib/types";
import { cn, toMinutes } from "@/lib/utils";

/** One person's or section's published week: today at a glance, the full week, downloads. */
export function PersonalTimetable({ query, view, name, emptyText }: {
  query: string;
  view: "section" | "faculty";
  name: string;
  emptyText: string;
}) {
  const [data, setData] = useState<{ query: string; live: LiveTimetable } | null>(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<Session | null>(null);
  const [now, setNow] = useState<Date | null>(null);

  useEffect(() => {
    let active = true;
    api<LiveTimetable>(`/api/timetable/live?${query}`)
      .then((live) => active && setData({ query, live }))
      .catch((e: Error) => active && setError(e.message));
    return () => {
      active = false;
    };
  }, [query]);
  useEffect(() => {
    const tick = () => setNow(new Date());
    tick();
    const timer = setInterval(tick, 60_000);
    return () => clearInterval(timer);
  }, []);

  const live = data?.query === query ? data.live : null;
  const sessions = useMemo(() => (live ? buildSessions(live.schedule, view) : []), [live, view]);
  const fail = (e: Error) => setError(e.message);

  if (error && !live) return <Notice tone="error">{error}</Notice>;
  if (!live) return <p className="py-20 text-center text-sm text-slate-600">Loading timetable…</p>;
  if (live.schedule.length === 0) return <Panel><Empty title="No published timetable yet">{emptyText}</Empty></Panel>;

  const today = now ? todayName(now) : "";
  const minutes = now ? now.getHours() * 60 + now.getMinutes() : 0;
  const todays = sessions.filter((s) => s.day === today).sort((a, b) => toMinutes(a.start) - toMinutes(b.start));
  const next = todays.find((s) => toMinutes(s.end) > minutes);

  return (
    <div className="space-y-5">
      {error && <Notice tone="error" onClose={() => setError("")}>{error}</Notice>}
      <Panel title={today ? `Today, ${today}` : "Today"}>
        {todays.length === 0 ? (
          <p className="px-5 py-5 text-sm text-slate-700">No classes today.</p>
        ) : (
          <ol className="flex gap-3 overflow-x-auto p-4">
            {todays.map((s) => {
              const over = toMinutes(s.end) <= minutes;
              const running = !over && toMinutes(s.start) <= minutes;
              return (
                <li key={s.id} className={cn("w-56 shrink-0 rounded-md border p-3", s === next ? "border-slate-900" : "border-slate-200", over && "bg-slate-50 text-slate-600")}>
                  <p className="flex items-center justify-between text-sm tabular-nums">
                    <span className="font-semibold">{s.start} to {s.end}</span>
                    {s === next && <span className="rounded-sm bg-slate-900 px-1.5 py-0.5 text-[11.5px] font-medium text-white">{running ? "Now" : "Next"}</span>}
                  </p>
                  <p className="mt-1.5 text-sm font-medium">{s.codes.join(" / ")} {s.subject}</p>
                  <p className="mt-0.5 text-sm">{s.room}{s.campus ? `, ${s.campus}` : ""}</p>
                  <p className="text-sm">{view === "section" ? s.faculty : s.sections.join(", ")}</p>
                </li>
              );
            })}
          </ol>
        )}
      </Panel>

      <Panel
        title={`${name}, weekly timetable`}
        description={live.published_at ? `Published ${friendlyDate(live.published_at)}` : undefined}
        actions={
          <>
            <Btn icon={CalendarPlus} onClick={() => void downloadFile(`/api/timetable/live.ics?${query}`, "timetable.ics").catch(fail)}>Add to calendar</Btn>
            <Btn icon={Download} onClick={() => void downloadFile(`/api/timetable/live.xlsx?${query}`, "timetable.xlsx").catch(fail)}>Excel</Btn>
            <Btn icon={Printer} className="hidden sm:inline-flex" onClick={() => window.print()}>Print</Btn>
          </>
        }
      >
        <div className="print-area">
          <p className="hidden px-2 pb-2 text-lg font-semibold print:block">{name} · weekly timetable</p>
          <WeekGrid rows={live.schedule} view={view} onSelect={setSelected} caption={`Weekly timetable of ${name}`} />
        </div>
      </Panel>
      <ClassDetails session={selected} editable={false} onMove={() => undefined} onClose={() => setSelected(null)} />
    </div>
  );
}
