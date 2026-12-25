"use client";

import { useMemo, useState } from "react";
import { Empty, Segmented } from "@/components/ui/kit";
import { WeekGrid } from "@/components/timetable/WeekGrid";
import type { Session, View } from "@/lib/timetable";
import type { ApiScheduleEntry } from "@/lib/types";

type Entity = { id: number; name: string; detail: string };

/** Browse any timetable by section, faculty member or room. */
export function TimetableViewer({ rows, onSelect, selectedKey, toolbar }: {
  rows: ApiScheduleEntry[];
  onSelect?: (session: Session) => void;
  selectedKey?: string | null;
  toolbar?: React.ReactNode;
}) {
  const [view, setView] = useState<View>("section");
  const [chosen, setChosen] = useState<Partial<Record<View, number>>>({});

  const entities = useMemo(() => {
    const maps: Record<View, Map<number, Entity>> = { section: new Map(), faculty: new Map(), room: new Map() };
    for (const r of rows) {
      maps.section.set(r.class_id, { id: r.class_id, name: r.class_name, detail: `${r.department}, semester ${r.semester}` });
      if (r.faculty_id) maps.faculty.set(r.faculty_id, { id: r.faculty_id, name: r.faculty_name, detail: "" });
      if (r.room_id) maps.room.set(r.room_id, { id: r.room_id, name: r.room_name, detail: r.campus ?? "" });
    }
    const sort = (m: Map<number, Entity>) =>
      [...m.values()].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    return { section: sort(maps.section), faculty: sort(maps.faculty), room: sort(maps.room) };
  }, [rows]);

  const list = entities[view];
  const current = list.find((e) => e.id === chosen[view]) ?? list[0];
  const visible = useMemo(() => {
    if (!current) return [];
    const key = view === "section" ? "class_id" : view === "faculty" ? "faculty_id" : "room_id";
    return rows.filter((r) => r[key] === current.id);
  }, [rows, view, current]);
  const periods = useMemo(() => {
    const semesters = new Set(visible.map((r) => `${r.department}|${r.semester}`));
    return view === "section" ? rows.filter((r) => semesters.has(`${r.department}|${r.semester}`)) : visible;
  }, [rows, visible, view]);

  if (!current) return <Empty title="No classes to show" />;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 px-4 py-3">
        <Segmented
          label="View by"
          value={view}
          onChange={setView}
          options={[
            { value: "section", label: "Section" },
            { value: "faculty", label: "Faculty" },
            { value: "room", label: "Room" },
          ]}
        />
        <select
          aria-label={`Choose a ${view}`}
          className="h-9 max-w-full rounded-md border border-slate-300 bg-white px-2.5 text-sm font-medium text-slate-900"
          value={current.id}
          onChange={(e) => setChosen({ ...chosen, [view]: Number(e.target.value) })}
        >
          {list.map((e) => (
            <option key={e.id} value={e.id}>{e.name}{e.detail && ` (${e.detail})`}</option>
          ))}
        </select>
        <div className="ml-auto flex flex-wrap items-center gap-2">{toolbar}</div>
      </div>
      <div className="print-area">
        <p className="hidden px-2 pb-2 text-lg font-semibold print:block">{current.name} · weekly timetable</p>
        <WeekGrid
          rows={visible}
          periods={periods}
          view={view}
          onSelect={onSelect}
          selectedKey={selectedKey}
          caption={`Weekly timetable of ${current.name}`}
        />
      </div>
    </div>
  );
}
