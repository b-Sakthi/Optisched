"use client";

import { CalendarSearch, Download, Search } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Btn, controlClass, DataTable, Empty, Field, Notice, Panel, Segmented, Stat, Td } from "@/components/ui/kit";
import { api, downloadFile } from "@/lib/api";
import { DAYS, friendlyDate } from "@/lib/timetable";
import type { FacultyMember, Room, Term } from "@/lib/types";
import { cn } from "@/lib/utils";

type Tab = "free" | "meeting" | "history" | "rooms" | "workload" | "terms";

export function ReportsPanel({ role }: { role: "admin" | "faculty" }) {
  const [tab, setTab] = useState<Tab>("free");
  const [error, setError] = useState("");
  const fail = useCallback((e: unknown) => setError(e instanceof Error ? e.message : "The report failed."), []);
  return (
    <div className="space-y-5">
      <Segmented<Tab>
        label="Report"
        value={tab}
        onChange={(t) => {
          setTab(t);
          setError("");
        }}
        options={[
          { value: "free", label: "Who is free" },
          { value: "meeting", label: "Find a meeting time" },
          { value: "history", label: "Room history" },
          { value: "rooms", label: "Room use" },
          ...(role === "admin"
            ? [{ value: "workload" as Tab, label: "Faculty workload" }, { value: "terms" as Tab, label: "Terms and holidays" }]
            : []),
        ]}
      />
      {error && <Notice tone="error" onClose={() => setError("")}>{error}</Notice>}
      {tab === "free" && <FreeNow fail={fail} />}
      {tab === "meeting" && <MeetingFinder fail={fail} />}
      {tab === "history" && <RoomHistory fail={fail} />}
      {tab === "rooms" && <RoomUse fail={fail} />}
      {tab === "workload" && <Workload fail={fail} />}
      {tab === "terms" && <Terms fail={fail} />}
    </div>
  );
}

type Fail = { fail: (e: unknown) => void };

// ---------------------------------------------------------------- who is free
type FreeFaculty = {
  day: string; from: string; to: string; note: string | null;
  free: { id: number; name: string; department: string; email: string; free_until: string | null; next_class: string | null }[];
  busy: { id: number; name: string; department: string; reason: string; until: string | null }[];
};
type FreeRooms = { rooms: { id: number; name: string; room_type: string; capacity: number; building: string | null; campus: string | null }[] };

function FreeNow({ fail }: Fail) {
  const [when, setWhen] = useState<"now" | "other">("now");
  const [day, setDay] = useState("Monday");
  const [time, setTime] = useState("10:00");
  const [minutes, setMinutes] = useState(60);
  const [department, setDepartment] = useState("");
  const [departments, setDepartments] = useState<string[]>([]);
  const [data, setData] = useState<FreeFaculty | null>(null);
  const [rooms, setRooms] = useState<FreeRooms["rooms"]>([]);

  const query = `minutes=${minutes}${when === "other" ? `&day=${day}&time=${time}` : ""}`;
  const forFaculty = `${query}${department ? `&department=${encodeURIComponent(department)}` : ""}`;

  useEffect(() => {
    let active = true;
    Promise.all([
      api<FreeFaculty>(`/api/reports/free-faculty?${forFaculty}`),
      api<FreeRooms>(`/api/reports/free-rooms?${query}`),
    ])
      .then(([f, r]) => {
        if (!active) return;
        setData(f);
        setRooms(r.rooms);
        setDepartments((d) => (d.length ? d : [...new Set([...f.free, ...f.busy].map((p) => p.department))].sort()));
      })
      .catch(fail);
    return () => {
      active = false;
    };
  }, [forFaculty, query, fail]);

  return (
    <>
      <Panel
        title="Who is free"
        description={data ? `${data.day}, ${data.from} to ${data.to}` : "Checking…"}
        actions={
          <>
            <Btn icon={Download} onClick={() => void downloadFile(`/api/reports/free-faculty?${forFaculty}&format=xlsx`, "free-faculty.xlsx").catch(fail)}>Excel</Btn>
            <Btn icon={Download} onClick={() => void downloadFile(`/api/reports/free-faculty?${forFaculty}&format=csv`, "free-faculty.csv").catch(fail)}>CSV</Btn>
          </>
        }
      >
        <div className="grid gap-4 border-b border-slate-200 p-5 sm:grid-cols-3 lg:grid-cols-5">
          <Field label="When">
            {(id) => (
              <select id={id} className={controlClass} value={when} onChange={(e) => setWhen(e.target.value as "now" | "other")}>
                <option value="now">Right now</option>
                <option value="other">Another time</option>
              </select>
            )}
          </Field>
          {when === "other" && (
            <>
              <Field label="Day">
                {(id) => <select id={id} className={controlClass} value={day} onChange={(e) => setDay(e.target.value)}>{DAYS.map((d) => <option key={d}>{d}</option>)}</select>}
              </Field>
              <Field label="From">
                {(id) => <input id={id} type="time" required className={controlClass} value={time} onChange={(e) => e.target.value && setTime(e.target.value)} />}
              </Field>
            </>
          )}
          <Field label="For how long">
            {(id) => (
              <select id={id} className={controlClass} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
                {[[15, "15 minutes"], [30, "30 minutes"], [60, "1 hour"], [120, "2 hours"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            )}
          </Field>
          <Field label="Department">
            {(id) => (
              <select id={id} className={controlClass} value={department} onChange={(e) => setDepartment(e.target.value)}>
                <option value="">All</option>
                {departments.map((d) => <option key={d}>{d}</option>)}
              </select>
            )}
          </Field>
        </div>
        {data?.note && <div className="px-5 pt-5"><Notice>{data.note}</Notice></div>}
        {data && (
          <div className="grid lg:grid-cols-2 lg:divide-x lg:divide-slate-200">
            <div>
              <h3 className="px-5 pt-4 text-sm font-semibold text-emerald-900">Free: {data.free.length}</h3>
              <DataTable head={["Name", "Department", "Free until"]}>
                {data.free.map((p) => (
                  <tr key={p.id}>
                    <Td><span className="font-medium">{p.name}</span></Td>
                    <Td>{p.department}</Td>
                    <Td>{p.free_until ?? "End of day"}{p.next_class && <span className="block text-xs text-slate-600">then {p.next_class}</span>}</Td>
                  </tr>
                ))}
              </DataTable>
            </div>
            <div className="border-t border-slate-200 lg:border-t-0">
              <h3 className="px-5 pt-4 text-sm font-semibold text-slate-900">Busy: {data.busy.length}</h3>
              <DataTable head={["Name", "Reason", "Until"]}>
                {data.busy.map((p) => (
                  <tr key={p.id}>
                    <Td className="font-medium">{p.name}</Td>
                    <Td>{p.reason}</Td>
                    <Td>{p.until ?? "–"}</Td>
                  </tr>
                ))}
              </DataTable>
            </div>
          </div>
        )}
      </Panel>
      <Panel title={`Free rooms: ${rooms.length}`} description="At the same time as above">
        <ul className="flex flex-wrap gap-2 p-5">
          {rooms.map((r) => (
            <li key={r.id} className="rounded-md border border-slate-200 px-3 py-1.5 text-sm">
              <span className="font-medium text-slate-900">{r.name}</span>{" "}
              <span className="text-slate-600">{r.capacity} seats{r.room_type === "lab" ? ", lab" : ""}{r.campus ? `, ${r.campus}` : ""}</span>
            </li>
          ))}
        </ul>
      </Panel>
    </>
  );
}

// ---------------------------------------------------------------- meetings
type Slot = { day: string; start_time: string; end_time: string; free: number; total: number; missing: string[] };

function MeetingFinder({ fail }: Fail) {
  const [people, setPeople] = useState<FacultyMember[]>([]);
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const [search, setSearch] = useState("");
  const [minutes, setMinutes] = useState(60);
  const [slots, setSlots] = useState<Slot[] | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<FacultyMember[]>("/api/faculty").then((f) => setPeople(f.filter((p) => p.is_active))).catch(fail);
  }, [fail]);
  const visible = people.filter((p) => `${p.name} ${p.department}`.toLowerCase().includes(search.toLowerCase()));
  const allVisible = visible.length > 0 && visible.every((p) => chosen.has(p.id));

  async function find() {
    setBusy(true);
    try {
      const result = await api<{ options: Slot[] }>("/api/reports/meeting-slots", { method: "POST", body: { faculty_ids: [...chosen], minutes } });
      setSlots(result.options);
    } catch (e) {
      fail(e);
    }
    setBusy(false);
  }

  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Panel title="Who should attend" description={`${chosen.size} chosen`}>
        <div className="space-y-3 p-5">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-500" aria-hidden />
            <input aria-label="Search by name or department" placeholder="Name or department" className={cn(controlClass, "pl-9")} value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <label className="flex items-center gap-2.5 border-b border-slate-200 pb-2 text-sm font-medium">
            <input
              type="checkbox"
              className="h-4 w-4 accent-slate-900"
              checked={allVisible}
              onChange={() => {
                const next = new Set(chosen);
                visible.forEach((p) => (allVisible ? next.delete(p.id) : next.add(p.id)));
                setChosen(next);
              }}
            />
            Everyone in this list ({visible.length})
          </label>
          <ul className="max-h-80 space-y-0.5 overflow-y-auto">
            {visible.map((p) => (
              <li key={p.id}>
                <label className="flex items-center gap-2.5 rounded px-1 py-1.5 text-sm hover:bg-slate-50">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-slate-900"
                    checked={chosen.has(p.id)}
                    onChange={() => {
                      const next = new Set(chosen);
                      if (!next.delete(p.id)) next.add(p.id);
                      setChosen(next);
                    }}
                  />
                  <span className="text-slate-900">{p.name}</span>
                  <span className="text-slate-600">{p.department}</span>
                </label>
              </li>
            ))}
          </ul>
          <div className="flex items-end gap-3 border-t border-slate-200 pt-4">
            <Field label="Length">
              {(id) => (
                <select id={id} className={controlClass} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
                  {[[30, "30 minutes"], [60, "1 hour"], [90, "1 h 30 min"], [120, "2 hours"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              )}
            </Field>
            <Btn tone="primary" icon={CalendarSearch} busy={busy} disabled={chosen.size === 0} onClick={() => void find()}>Find times</Btn>
          </div>
        </div>
      </Panel>
      <Panel title="Best times" description="Based on published classes and unavailable hours">
        {!slots ? (
          <Empty title="Choose people first">The times when most of them are free will be listed here.</Empty>
        ) : (
          <DataTable head={["Time", "Free", "Missing"]}>
            {slots.slice(0, 15).map((s) => (
              <tr key={`${s.day}${s.start_time}`}>
                <Td className="whitespace-nowrap font-medium">{s.day}, {s.start_time} to {s.end_time}</Td>
                <Td className={s.free === s.total ? "font-semibold text-emerald-800" : ""}>{s.free} of {s.total}</Td>
                <Td>{s.missing.length > 4 ? `${s.missing.slice(0, 3).join(", ")} and ${s.missing.length - 3} more` : s.missing.join(", ") || "Nobody"}</Td>
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------- room history
type History = {
  room: { name: string; capacity: number; campus: string | null }; term: string | null; from: string; to: string;
  classes_held: number; hours: number; days_used: number;
  by_class: { class_name: string; subject_code: string; subject_name: string; faculty_name: string; semester: number; periods: number; hours: number; last_held: string }[];
};

function RoomHistory({ fail }: Fail) {
  const [rooms, setRooms] = useState<Room[]>([]);
  const [terms, setTerms] = useState<Term[]>([]);
  const [room, setRoom] = useState("");
  const [term, setTerm] = useState("");
  const [semester, setSemester] = useState("");
  const [data, setData] = useState<History | null>(null);

  useEffect(() => {
    Promise.all([api<Room[]>("/api/rooms"), api<Term[]>("/api/terms")])
      .then(([r, t]) => {
        setRooms(r);
        setTerms(t);
        setRoom(String(r[0]?.id ?? ""));
        setTerm(String(t.find((x) => x.is_current)?.id ?? ""));
      })
      .catch(fail);
  }, [fail]);
  const query = `room_id=${room}${term ? `&term_id=${term}` : ""}${semester ? `&semester=${semester}` : ""}`;
  useEffect(() => {
    if (!room) return;
    let active = true;
    api<History>(`/api/reports/room-history?${query}`).then((d) => active && setData(d)).catch(fail);
    return () => {
      active = false;
    };
  }, [room, query, fail]);

  return (
    <Panel
      title="Classes held in a room"
      description={data ? `${friendlyDate(data.from)} to ${friendlyDate(data.to)}${data.term ? `, ${data.term}` : ". Add a term to count a whole semester."}` : undefined}
      actions={<Btn icon={Download} disabled={!data} onClick={() => void downloadFile(`/api/reports/room-history?${query}&format=xlsx`, "room-history.xlsx").catch(fail)}>Excel</Btn>}
    >
      <div className="grid gap-4 border-b border-slate-200 p-5 sm:grid-cols-3">
        <Field label="Room">
          {(id) => <select id={id} className={controlClass} value={room} onChange={(e) => setRoom(e.target.value)}>{rooms.map((r) => <option key={r.id} value={r.id}>{r.name}{r.campus ? ` (${r.campus})` : ""}</option>)}</select>}
        </Field>
        <Field label="Term">
          {(id) => (
            <select id={id} className={controlClass} value={term} onChange={(e) => setTerm(e.target.value)}>
              <option value="">Current term or last 30 days</option>
              {terms.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          )}
        </Field>
        <Field label="Semester of the class">
          {(id) => (
            <select id={id} className={controlClass} value={semester} onChange={(e) => setSemester(e.target.value)}>
              <option value="">All</option>
              {[1, 2, 3, 4, 5, 6, 7, 8].map((s) => <option key={s}>{s}</option>)}
            </select>
          )}
        </Field>
      </div>
      {data && (
        <>
          <dl className="grid grid-cols-3 divide-x divide-slate-200 border-b border-slate-200">
            <Stat label="Classes held" value={data.classes_held} />
            <Stat label="Hours" value={data.hours} />
            <Stat label="Days used" value={data.days_used} />
          </dl>
          {data.by_class.length === 0 ? (
            <Empty title="No classes in this period">Classes are counted from the day a timetable was published.</Empty>
          ) : (
            <DataTable head={["Section", "Subject", "Faculty", "Classes", "Hours", "Last held"]}>
              {data.by_class.map((c) => (
                <tr key={`${c.class_name}${c.subject_code}${c.faculty_name}`}>
                  <Td className="font-medium">{c.class_name}</Td>
                  <Td>{c.subject_code} {c.subject_name}</Td>
                  <Td>{c.faculty_name}</Td>
                  <Td>{c.periods}</Td>
                  <Td>{c.hours}</Td>
                  <Td className="whitespace-nowrap">{friendlyDate(c.last_held)}</Td>
                </tr>
              ))}
            </DataTable>
          )}
        </>
      )}
    </Panel>
  );
}

// ---------------------------------------------------------------- room use
type Use = {
  open_hours_per_week: number; average_percent: number;
  rooms: { id: number; name: string; room_type: string; capacity: number; campus: string | null; periods_per_week: number; hours_per_week: number; percent: number }[];
  busy_by_time: { days: string[]; times: string[]; counts: number[][]; rooms: number };
};

function RoomUse({ fail }: Fail) {
  const [data, setData] = useState<Use | null>(null);
  useEffect(() => {
    api<Use>("/api/reports/room-utilisation").then(setData).catch(fail);
  }, [fail]);
  if (!data) return <p className="py-16 text-center text-sm text-slate-600">Loading…</p>;
  const { busy_by_time: heat } = data;
  return (
    <>
      <Panel title="How busy the campus is" description={`Rooms in use at each time, out of ${heat.rooms}`}>
        <div className="overflow-x-auto p-5">
          <table className="w-full min-w-[640px] border-separate border-spacing-1 text-center text-sm tabular-nums">
            <thead>
              <tr>
                <td />
                {heat.times.map((t) => <th key={t} scope="col" className="pb-1 text-xs font-medium text-slate-600">{t}</th>)}
              </tr>
            </thead>
            <tbody>
              {heat.days.map((d, i) => (
                <tr key={d}>
                  <th scope="row" className="pr-3 text-left font-medium text-slate-800">{d}</th>
                  {heat.counts[i].map((n, j) => {
                    const share = heat.rooms ? n / heat.rooms : 0;
                    return (
                      <td
                        key={heat.times[j]}
                        className="h-10 rounded"
                        style={{ background: `color-mix(in oklab, #1e3a8a ${Math.round(share * 90)}%, #f1f5f9)`, color: share > 0.45 ? "#fff" : "#0f172a" }}
                      >
                        {n}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel
        title="Use of each room"
        description={`Share of the ${data.open_hours_per_week} teaching hours a week. Average ${data.average_percent}%.`}
        actions={<Btn icon={Download} onClick={() => void downloadFile("/api/reports/room-utilisation?format=xlsx", "rooms.xlsx").catch(fail)}>Excel</Btn>}
      >
        <DataTable head={["Room", "Seats", "Campus", "Periods a week", "Use"]}>
          {[...data.rooms].sort((a, b) => b.percent - a.percent).map((r) => (
            <tr key={r.id}>
              <Td className="font-medium">{r.name}{r.room_type === "lab" && <span className="font-normal text-slate-600"> (lab)</span>}</Td>
              <Td>{r.capacity}</Td>
              <Td>{r.campus ?? "–"}</Td>
              <Td>{r.periods_per_week}</Td>
              <Td className="min-w-48">
                <span className="flex items-center gap-3">
                  <span className="w-12 text-right">{r.percent}%</span>
                  <span className="h-2.5 flex-1 rounded-r bg-slate-100"><span className="block h-2.5 rounded-r bg-blue-900" style={{ width: `${Math.min(100, r.percent)}%` }} /></span>
                </span>
              </Td>
            </tr>
          ))}
        </DataTable>
      </Panel>
    </>
  );
}

// ---------------------------------------------------------------- workload
type Load = { id: number; name: string; department: string; periods_per_week: number; hours_per_week: number; teaching_days: number; busiest_day_periods: number; campuses: string[]; limit_per_week: number | null };

function Workload({ fail }: Fail) {
  const [data, setData] = useState<Load[] | null>(null);
  useEffect(() => {
    api<Load[]>("/api/reports/faculty-workload").then(setData).catch(fail);
  }, [fail]);
  if (!data) return <p className="py-16 text-center text-sm text-slate-600">Loading…</p>;
  return (
    <Panel
      title="Faculty workload"
      description="From the published timetable. A joint class counts once."
      actions={<Btn icon={Download} onClick={() => void downloadFile("/api/reports/faculty-workload?format=xlsx", "workload.xlsx").catch(fail)}>Excel</Btn>}
    >
      <DataTable head={["Name", "Department", "Periods a week", "Hours", "Days", "Most in a day", "Campuses"]}>
        {[...data].sort((a, b) => b.periods_per_week - a.periods_per_week).map((p) => (
          <tr key={p.id}>
            <Td className="font-medium">{p.name}</Td>
            <Td>{p.department}</Td>
            <Td className="font-semibold">{p.periods_per_week}{p.limit_per_week && <span className="font-normal text-slate-600"> of {p.limit_per_week}</span>}</Td>
            <Td>{p.hours_per_week}</Td>
            <Td>{p.teaching_days}</Td>
            <Td>{p.busiest_day_periods}</Td>
            <Td>{p.campuses.join(", ") || "–"}</Td>
          </tr>
        ))}
      </DataTable>
    </Panel>
  );
}

// ---------------------------------------------------------------- terms
const BLANK = { id: 0, name: "", start_date: "", end_date: "", holidays: [] as string[], is_current: true };

function Terms({ fail }: Fail) {
  const [terms, setTerms] = useState<Term[]>([]);
  const [form, setForm] = useState<Term>(BLANK);
  const [holiday, setHoliday] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api<Term[]>("/api/terms").then(setTerms).catch(fail), [fail]);
  useEffect(() => {
    void load();
  }, [load]);

  async function save() {
    setBusy(true);
    try {
      const { id, ...body } = form;
      await api(id ? `/api/terms/${id}` : "/api/terms", { method: id ? "PUT" : "POST", body });
      setForm(BLANK);
      await load();
    } catch (e) {
      fail(e);
    }
    setBusy(false);
  }

  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Panel title={form.id ? `Edit ${form.name}` : "Add a term"} description="Term dates and holidays decide which classes count as held, and how long calendar downloads run.">
        <form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <Field label="Name">{(id) => <input id={id} required maxLength={100} placeholder="Even semester 2027" className={controlClass} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
          <div className="grid grid-cols-2 gap-4">
            <Field label="Starts">{(id) => <input id={id} type="date" required className={controlClass} value={form.start_date} onChange={(e) => setForm({ ...form, start_date: e.target.value })} />}</Field>
            <Field label="Ends">{(id) => <input id={id} type="date" required min={form.start_date} className={controlClass} value={form.end_date} onChange={(e) => setForm({ ...form, end_date: e.target.value })} />}</Field>
          </div>
          <div className="flex items-end gap-2">
            <Field label="Holiday" className="flex-1">{(id) => <input id={id} type="date" min={form.start_date} max={form.end_date} className={controlClass} value={holiday} onChange={(e) => setHoliday(e.target.value)} />}</Field>
            <Btn disabled={!holiday} onClick={() => { setForm({ ...form, holidays: [...new Set([...form.holidays, holiday])].sort() }); setHoliday(""); }}>Add</Btn>
          </div>
          {form.holidays.length > 0 && (
            <ul className="flex flex-wrap gap-2">
              {form.holidays.map((h) => (
                <li key={h}>
                  <button type="button" className="rounded-md border border-slate-300 px-2 py-1 text-xs text-slate-800 hover:bg-slate-50" aria-label={`Remove ${friendlyDate(h)}`} onClick={() => setForm({ ...form, holidays: form.holidays.filter((x) => x !== h) })}>
                    {friendlyDate(h)} ×
                  </button>
                </li>
              ))}
            </ul>
          )}
          <label className="flex items-center gap-2.5 text-sm text-slate-800">
            <input type="checkbox" className="h-4 w-4 accent-slate-900" checked={form.is_current} onChange={(e) => setForm({ ...form, is_current: e.target.checked })} />
            This is the current term
          </label>
          <div className="flex gap-2">
            <Btn type="submit" tone="primary" busy={busy}>{form.id ? "Save term" : "Add term"}</Btn>
            {form.id > 0 && <Btn onClick={() => setForm(BLANK)}>Cancel</Btn>}
          </div>
        </form>
      </Panel>
      <Panel title="Terms">
        {terms.length === 0 ? <Empty title="No terms yet">Add the current semester to get exact room history.</Empty> : (
          <DataTable head={["Term", "Dates", "Holidays", ""]}>
            {terms.map((t) => (
              <tr key={t.id}>
                <Td className="font-medium">{t.name}{t.is_current && <span className="block text-xs font-normal text-emerald-800">Current</span>}</Td>
                <Td>{friendlyDate(t.start_date)} to {friendlyDate(t.end_date)}</Td>
                <Td>{t.holidays.length}</Td>
                <Td className="whitespace-nowrap text-right">
                  <Btn onClick={() => setForm(t)}>Edit</Btn>
                </Td>
              </tr>
            ))}
          </DataTable>
        )}
      </Panel>
    </div>
  );
}
