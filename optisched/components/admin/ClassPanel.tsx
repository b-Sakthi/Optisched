"use client";

import { ArrowLeft, Move } from "lucide-react";
import { useEffect, useState } from "react";
import { WeekGrid } from "@/components/timetable/WeekGrid";
import { Btn, controlClass, Field, Modal, Notice, Panel } from "@/components/ui/kit";
import { api } from "@/lib/api";
import type { Session } from "@/lib/timetable";
import type { ApiScheduleEntry, MoveOption, MoveOptions, Quality, ValidationReport } from "@/lib/types";

export type MoveResult = { schedule: ApiScheduleEntry[]; validation: ValidationReport; quality: Quality };

/** Details of one class, with the option to move it or change its room. */
export function ClassDetails({ session, editable, onMove, onClose }: {
  session: Session | null;
  editable: boolean;
  onMove: () => void;
  onClose: () => void;
}) {
  return (
    <Modal open={Boolean(session)} onClose={onClose} title={session?.codes.join(" / ") ?? "Class"}>
      {session && (
        <>
          <p className="text-base text-slate-900">{session.subject}</p>
          <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
            {[
              ["When", `${session.day}, ${session.start} to ${session.end}`],
              ["Room", `${session.room}${session.campus ? `, ${session.campus}` : ""}`],
              ["Faculty", session.faculty],
              [session.sections.length > 1 ? "Sections" : "Section", session.sections.join(", ")],
              ...(session.isJoint ? [["Joint class", session.rows[0].combined_group ?? ""]] : []),
              ...(session.basket ? [["Elective basket", session.basket]] : []),
            ].map(([label, value]) => (
              <div key={label} className="contents">
                <dt className="text-slate-600">{label}</dt>
                <dd className="font-medium text-slate-900">{value}</dd>
              </div>
            ))}
          </dl>
          {editable && (
            <div className="mt-6 border-t border-slate-200 pt-4">
              <Btn tone="primary" icon={Move} onClick={onMove}>Move or change room</Btn>
            </div>
          )}
        </>
      )}
    </Modal>
  );
}

export function MovePanel({ schedule, session, onDone, onCancel }: {
  schedule: ApiScheduleEntry[];
  session: Session;
  onDone: (result: MoveResult) => void;
  onCancel: () => void;
}) {
  const [data, setData] = useState<MoveOptions | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    api<MoveOptions>("/api/timetable/move-options", {
      method: "POST",
      body: { schedule, session_key: session.sessionKey },
    })
      .then((d) => active && setData(d))
      .catch((e: Error) => active && setError(e.message));
    return () => {
      active = false;
    };
  }, [schedule, session.sessionKey]);

  async function move(day: string, start: string, roomId?: number) {
    setBusy(true);
    setError("");
    try {
      onDone(
        await api<MoveResult>("/api/timetable/move", {
          method: "POST",
          body: { schedule, session_key: session.sessionKey, day, start_time: start, room_id: roomId ?? null },
        }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "The class could not be moved.");
      setBusy(false);
    }
  }

  const possible = data?.options.filter((o: MoveOption) => o.allowed && !o.is_current).length ?? 0;
  return (
    <Panel
      title={`Move ${session.codes.join(" / ")}`}
      description={
        data
          ? `${data.sections.join(", ")} with ${data.faculty.join(", ")}. ${possible} other time${possible === 1 ? "" : "s"} work${possible === 1 ? "s" : ""} without any conflict.`
          : "Checking every time of the week…"
      }
      actions={<Btn icon={ArrowLeft} onClick={onCancel}>Back without moving</Btn>}
    >
      {error && <div className="p-4"><Notice tone="error">{error}</Notice></div>}
      {data && (
        <>
          {data.rooms.length > 1 && (
            <div className="border-b border-slate-200 px-5 py-4">
              <Field label="Room at the current time" className="max-w-xs">
                {(id) => (
                  <select
                    id={id}
                    disabled={busy}
                    className={controlClass}
                    value={data.rooms.find((r) => r.is_current)?.id ?? ""}
                    onChange={(e) => void move(session.day, session.start, Number(e.target.value))}
                  >
                    {data.rooms.map((r) => (
                      <option key={r.id} value={r.id}>{r.name} ({r.capacity} seats{r.campus ? `, ${r.campus}` : ""})</option>
                    ))}
                  </select>
                )}
              </Field>
            </div>
          )}
          <fieldset disabled={busy} className="min-w-0 disabled:opacity-60">
            <WeekGrid
              rows={[]}
              view="section"
              periods={data.options.map((o) => ({ start_time: o.start_time, end_time: o.first_period_end }))}
              days={[...new Set(data.options.map((o) => o.day))]}
              moveOptions={data.options}
              onMove={(o) => void move(o.day, o.start_time)}
              caption={`Times ${session.codes.join(" / ")} could move to`}
            />
          </fieldset>
        </>
      )}
    </Panel>
  );
}
