"use client";

import { Pencil, Plus, Search, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ImportPanel } from "@/components/admin/ImportPanel";
import { Btn, controlClass, DataTable, Empty, Field, Modal, Notice, Panel, Td } from "@/components/ui/kit";
import { api } from "@/lib/api";
import { DAYS } from "@/lib/timetable";
import type {
  AcademicOverview, CourseOffering, FacultyAvailability, FacultyMember, FacultySubjectMapping, Room, Section, Subject,
} from "@/lib/types";
import { cn } from "@/lib/utils";

type Data = {
  sections: Section[]; subjects: Subject[]; faculty: FacultyMember[]; rooms: Room[];
  offerings: CourseOffering[]; mappings: FacultySubjectMapping[]; availability: FacultyAvailability[];
};
type Key = keyof Data;
type Value = string | number | boolean | null;
type Item = { id: number };

type FormField = {
  name: string;
  label: string;
  type?: "text" | "email" | "number" | "select" | "checkbox" | "time";
  required?: boolean;
  hint?: string;
  min?: number;
  max?: number;
  initial?: Value;
  options?: (data: Data) => { value: string | number; label: string }[];
  suggestions?: (data: Data) => string[];
  half?: boolean;
};

type Entity<T extends Item> = {
  label: string;
  singular: string;
  help: string;
  path: string;
  editable: boolean;
  head: string[];
  cells: (item: T) => React.ReactNode[];
  text: (item: T) => string;
  name: (item: T) => string;
  fields: FormField[];
  toBody?: (values: Record<string, Value>) => Record<string, Value>;
};

const unique = (values: (string | null | undefined)[]) => [...new Set(values.filter((v): v is string => Boolean(v)))].sort();
const departments = (d: Data) => unique([...d.sections, ...d.faculty, ...d.subjects].map((x) => x.department));
const campuses = (d: Data) => unique([...d.rooms, ...d.sections].map((x) => x.campus));
const facultyOptions = (d: Data) => d.faculty.map((f) => ({ value: f.id, label: `${f.name} (${f.employee_id})` }));
const subjectOptions = (d: Data) => d.subjects.map((s) => ({ value: s.id, label: `${s.code} ${s.name}` }));
const status = (active: boolean) => (active ? "Active" : <span className="text-slate-600">Inactive</span>);
const ACTIVE: FormField = { name: "is_active", label: "Active", type: "checkbox", initial: true, hint: "Inactive records are kept but not scheduled." };
const ROOM_TYPES: Record<string, string> = { classroom: "Classroom", lecture_hall: "Lecture hall", lab: "Lab" };

function define<T extends Item>(entity: Entity<T>): Entity<Item> {
  return entity as unknown as Entity<Item>;
}

const ENTITIES: Record<Key, Entity<Item>> = {
  sections: define<Section>({
    label: "Sections", singular: "section", path: "/api/sections", editable: true,
    help: "Groups of students who share a timetable.",
    head: ["Section", "Department", "Semester", "Students", "Campus", "Courses", "Status"],
    cells: (s) => [s.name, s.department, s.semester, s.student_count ?? "–", s.campus ?? "–", s.offerings_count ?? 0, status(s.is_active)],
    text: (s) => `${s.name} ${s.department} ${s.semester} ${s.campus ?? ""}`,
    name: (s) => s.name,
    fields: [
      { name: "name", label: "Section", required: true, half: true },
      { name: "department", label: "Department", required: true, suggestions: departments, half: true },
      { name: "academic_year", label: "Year", type: "number", required: true, min: 1, max: 4, initial: 1, half: true },
      { name: "semester", label: "Semester", type: "number", required: true, min: 1, max: 8, initial: 1, half: true },
      { name: "student_count", label: "Students", type: "number", min: 1, max: 500, initial: 60, half: true, hint: "Only rooms with enough seats are used." },
      { name: "campus", label: "Home campus", suggestions: campuses, half: true },
      ACTIVE,
    ],
  }),
  subjects: define<Subject>({
    label: "Subjects", singular: "subject", path: "/api/subjects", editable: true,
    help: "Course codes. The same subject may have a different code in each department.",
    head: ["Code", "Subject", "Department", "Qualified faculty", "Sections"],
    cells: (s) => [s.code, s.name, s.department, s.qualifications_count ?? 0, s.offerings_count ?? 0],
    text: (s) => `${s.code} ${s.name} ${s.department}`,
    name: (s) => s.code,
    fields: [
      { name: "code", label: "Code", required: true, half: true },
      { name: "department", label: "Department", required: true, suggestions: departments, half: true },
      { name: "name", label: "Subject", required: true },
    ],
  }),
  faculty: define<FacultyMember>({
    label: "Faculty", singular: "faculty member", path: "/api/faculty", editable: true,
    help: "People who teach. Their email links a sign-in to their timetable.",
    head: ["Name", "ID", "Department", "Weekly periods", "Limits", "Status"],
    cells: (f) => [
      <>{f.name}<span className="block text-xs font-normal text-slate-600">{f.email}</span></>,
      f.employee_id, f.department, f.weekly_workload,
      f.max_periods_per_day || f.max_periods_per_week
        ? `${f.max_periods_per_day ?? "any"} a day, ${f.max_periods_per_week ?? "any"} a week`
        : "–",
      status(f.is_active),
    ],
    text: (f) => `${f.name} ${f.employee_id} ${f.department} ${f.email}`,
    name: (f) => f.name,
    fields: [
      { name: "employee_id", label: "Employee ID", required: true, half: true },
      { name: "name", label: "Name", required: true, half: true },
      { name: "email", label: "Email", type: "email", required: true, half: true },
      { name: "department", label: "Department", required: true, suggestions: departments, half: true },
      { name: "max_periods_per_day", label: "Most periods a day", type: "number", min: 1, max: 12, half: true, hint: "Empty means no personal limit." },
      { name: "max_periods_per_week", label: "Most periods a week", type: "number", min: 1, max: 60, half: true },
      ACTIVE,
    ],
  }),
  rooms: define<Room>({
    label: "Rooms", singular: "room", path: "/api/rooms", editable: true,
    help: "Classrooms, lecture halls and labs.",
    head: ["Room", "Type", "Seats", "Building", "Campus", "Status"],
    cells: (r) => [r.name, ROOM_TYPES[r.room_type] ?? r.room_type, r.capacity, r.building ?? "–", r.campus ?? "–", status(r.is_active)],
    text: (r) => `${r.name} ${r.room_type} ${r.building ?? ""} ${r.campus ?? ""}`,
    name: (r) => r.name,
    fields: [
      { name: "name", label: "Room", required: true, half: true },
      { name: "room_type", label: "Type", type: "select", required: true, initial: "classroom", half: true, options: () => Object.entries(ROOM_TYPES).map(([value, label]) => ({ value, label })) },
      { name: "capacity", label: "Seats", type: "number", required: true, min: 1, max: 2000, initial: 60, half: true },
      { name: "building", label: "Building", suggestions: (d) => unique(d.rooms.map((r) => r.building)), half: true },
      { name: "campus", label: "Campus", suggestions: campuses, half: true },
      ACTIVE,
    ],
  }),
  offerings: define<CourseOffering>({
    label: "Weekly requirements", singular: "requirement", path: "/api/course-offerings", editable: true,
    help: "What each section studies, with whom, and how often.",
    head: ["Section", "Subject", "Faculty", "Periods", "Room", "Taught with"],
    cells: (o) => [
      o.class_name, `${o.subject_code} ${o.subject_name}`, o.faculty_name,
      `${o.weekly_periods} a week${o.session_length && o.session_length > 1 ? `, ${o.session_length} together` : ""}`,
      o.requires_lab ? "Lab" : "Classroom",
      o.elective_basket ? `Elective: ${o.elective_basket}` : o.combined_group ? `Joint: ${o.combined_group}` : "–",
    ],
    text: (o) => `${o.class_name} ${o.subject_code} ${o.subject_name} ${o.faculty_name} ${o.combined_group ?? ""} ${o.elective_basket ?? ""}`,
    name: (o) => `${o.subject_code} for ${o.class_name}`,
    fields: [
      { name: "class_id", label: "Section", type: "select", required: true, options: (d) => d.sections.map((s) => ({ value: s.id, label: `${s.name} (${s.department}, semester ${s.semester})` })) },
      { name: "subject_id", label: "Subject", type: "select", required: true, options: subjectOptions },
      { name: "faculty_id", label: "Faculty", type: "select", required: true, options: facultyOptions },
      { name: "weekly_periods", label: "Periods a week", type: "number", required: true, min: 1, max: 35, initial: 3, half: true },
      { name: "session_length", label: "Periods together", type: "number", min: 1, max: 6, half: true, hint: "Empty: labs use the rule, theory uses 1." },
      { name: "requires_lab", label: "Needs a lab", type: "checkbox", initial: false },
      { name: "combined_group", label: "Joint class", suggestions: (d) => unique(d.offerings.map((o) => o.combined_group)), half: true, hint: "Same text for sections taught together." },
      { name: "elective_basket", label: "Elective basket", suggestions: (d) => unique(d.offerings.map((o) => o.elective_basket)), half: true, hint: "Same text for electives at the same time." },
      { name: "expected_students", label: "Students taking it", type: "number", min: 1, max: 1000, half: true, hint: "Only if fewer than the whole section." },
    ],
  }),
  mappings: define<FacultySubjectMapping>({
    label: "Qualifications", singular: "qualification", path: "/api/faculty-subjects", editable: false,
    help: "Who may teach what. A subject without entries can be taught by anyone.",
    head: ["Faculty", "ID", "Subject"],
    cells: (m) => [m.faculty_name, m.employee_id, `${m.subject_code} ${m.subject_name}`],
    text: (m) => `${m.faculty_name} ${m.employee_id} ${m.subject_code} ${m.subject_name}`,
    name: (m) => `${m.faculty_name} for ${m.subject_code}`,
    fields: [
      { name: "faculty_id", label: "Faculty", type: "select", required: true, options: facultyOptions },
      { name: "subject_id", label: "Subject", type: "select", required: true, options: subjectOptions },
    ],
  }),
  availability: define<FacultyAvailability>({
    label: "Availability", singular: "availability entry", path: "/api/faculty-availability", editable: false,
    help: "Hours when a faculty member cannot teach, or would like to.",
    head: ["Faculty", "Day", "Hours", "Kind", "Reason"],
    cells: (a) => [a.faculty_name, a.day, `${a.start_time} to ${a.end_time}`, a.is_available ? "Preferred" : "Unavailable", a.reason ?? "–"],
    text: (a) => `${a.faculty_name} ${a.day} ${a.reason ?? ""} ${a.is_available ? "preferred" : "unavailable"}`,
    name: (a) => `${a.faculty_name}, ${a.day} ${a.start_time}`,
    fields: [
      { name: "faculty_id", label: "Faculty", type: "select", required: true, options: facultyOptions },
      { name: "kind", label: "Kind", type: "select", required: true, initial: "no", half: true, options: () => [{ value: "no", label: "Unavailable (never scheduled)" }, { value: "yes", label: "Preferred (used if possible)" }] },
      { name: "day", label: "Day", type: "select", required: true, initial: "Monday", half: true, options: () => DAYS.map((d) => ({ value: d, label: d })) },
      { name: "start_time", label: "From", type: "time", required: true, initial: "09:00", half: true },
      { name: "end_time", label: "To", type: "time", required: true, initial: "11:00", half: true },
      { name: "reason", label: "Reason" },
    ],
    toBody: ({ kind, ...rest }) => ({ ...rest, is_available: kind === "yes" }),
  }),
};
const ORDER: Key[] = ["sections", "subjects", "faculty", "rooms", "offerings", "mappings", "availability"];
const PAGE = 100;

export function AcademicDataManagement({ onNavigateToTimetable, onNavigateToSettings }: {
  onNavigateToTimetable?: () => void;
  onNavigateToSettings?: () => void;
}) {
  const [data, setData] = useState<Data | null>(null);
  const [overview, setOverview] = useState<AcademicOverview | null>(null);
  const [tab, setTab] = useState<Key | "import">("sections");
  const [search, setSearch] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [message, setMessage] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const [form, setForm] = useState<{ key: Key; item: Item | null } | null>(null);
  const [removing, setRemoving] = useState<{ key: Key; item: Item } | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [summary, ...lists] = await Promise.all([
        api<AcademicOverview>("/api/academic-data/overview"),
        ...ORDER.map((k) => api<Item[]>(ENTITIES[k].path)),
      ]);
      const next = Object.fromEntries(ORDER.map((k, i) => [k, lists[i]])) as unknown as Data;
      setOverview(summary as AcademicOverview);
      setData(next);
      if (next.sections.length === 0) setTab("import");
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof Error ? e.message : "The data could not be loaded." });
    }
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- state is set after the requests resolve
    void load();
  }, [load]);

  const entity = tab === "import" ? null : ENTITIES[tab];
  const rows = useMemo(() => {
    if (!data || tab === "import") return [];
    const words = search.toLowerCase().split(/\s+/).filter(Boolean);
    return (data[tab] as Item[]).filter((item) => {
      const text = ENTITIES[tab].text(item).toLowerCase();
      return words.every((w) => text.includes(w));
    });
  }, [data, tab, search]);

  async function remove() {
    if (!removing) return;
    setBusy(true);
    const target = ENTITIES[removing.key];
    try {
      await api(`${target.path}/${removing.item.id}`, { method: "DELETE" });
      setMessage({ tone: "success", text: `${target.name(removing.item)} deleted.` });
      await load();
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof Error ? e.message : "It could not be deleted." });
    }
    setRemoving(null);
    setBusy(false);
  }

  if (!data) {
    return message ? <Notice tone="error">{message.text}</Notice> : <p className="py-20 text-center text-sm text-slate-600">Loading academic data…</p>;
  }
  const isEmpty = data.sections.length === 0;

  return (
    <div className="space-y-5">
      {message && <Notice tone={message.tone} onClose={() => setMessage(null)}>{message.text}</Notice>}
      {overview && !isEmpty && !overview.ready_for_scheduling && (
        <Notice tone="warning">Before you can generate: {overview.readiness_details.join(" ")}</Notice>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <nav aria-label="Kind of data" className="flex flex-wrap gap-1">
          {[...ORDER, "import" as const].map((k) => (
            <button
              key={k}
              type="button"
              aria-current={tab === k ? "page" : undefined}
              onClick={() => {
                setTab(k);
                setSearch("");
                setShown(PAGE);
              }}
              className={cn(
                "h-9 rounded-md px-3 text-sm font-medium",
                tab === k ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-200/60",
              )}
            >
              {k === "import" ? "Import" : ENTITIES[k].label}
              {k !== "import" && <span className={cn("ml-1.5 tabular-nums", tab === k ? "text-slate-300" : "text-slate-500")}>{data[k].length}</span>}
            </button>
          ))}
        </nav>
        {!isEmpty && (
          <div className="flex gap-2">
            {onNavigateToSettings && <Btn onClick={onNavigateToSettings}>Day and period timings</Btn>}
            {onNavigateToTimetable && overview?.ready_for_scheduling && <Btn tone="primary" onClick={onNavigateToTimetable}>Go to timetable</Btn>}
          </div>
        )}
      </div>

      {tab === "import" || !entity ? (
        <ImportPanel isEmpty={isEmpty} onImported={() => void load()} />
      ) : (
        <Panel
          title={entity.label}
          description={entity.help}
          actions={
            <>
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-500" aria-hidden />
                <input
                  type="search"
                  aria-label={`Search ${entity.label.toLowerCase()}`}
                  placeholder="Search"
                  className={cn(controlClass, "w-48 pl-9")}
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setShown(PAGE);
                  }}
                />
              </div>
              <Btn tone="primary" icon={Plus} onClick={() => setForm({ key: tab, item: null })}>Add {entity.singular}</Btn>
            </>
          }
        >
          {rows.length === 0 ? (
            <Empty
              title={search ? `Nothing matches "${search}"` : `No ${entity.label.toLowerCase()} yet`}
              action={!search && <Btn onClick={() => setTab("import")}>Import from Excel</Btn>}
            />
          ) : (
            <>
              <DataTable head={[...entity.head, <span key="actions" className="sr-only">Actions</span>]}>
                {rows.slice(0, shown).map((item) => (
                  <tr key={item.id} className="hover:bg-slate-50">
                    {entity.cells(item).map((cell, i) => <Td key={i} className={i === 0 ? "font-medium text-slate-900" : ""}>{cell}</Td>)}
                    <Td className="whitespace-nowrap py-1.5 text-right">
                      {entity.editable && (
                        <button type="button" aria-label={`Edit ${entity.name(item)}`} onClick={() => setForm({ key: tab, item })} className="rounded-md p-2 text-slate-600 hover:bg-slate-200/60 hover:text-slate-900">
                          <Pencil className="h-4 w-4" />
                        </button>
                      )}
                      <button type="button" aria-label={`Delete ${entity.name(item)}`} onClick={() => setRemoving({ key: tab, item })} className="rounded-md p-2 text-slate-600 hover:bg-rose-50 hover:text-rose-800">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </Td>
                  </tr>
                ))}
              </DataTable>
              {rows.length > shown && (
                <div className="border-t border-slate-200 p-3 text-center">
                  <Btn onClick={() => setShown(shown + 200)}>Show more ({rows.length - shown} left)</Btn>
                </div>
              )}
            </>
          )}
        </Panel>
      )}

      <Modal
        open={Boolean(form)}
        onClose={() => setForm(null)}
        title={form ? `${form.item ? "Edit" : "Add"} ${ENTITIES[form.key].singular}` : ""}
      >
        {form && (
          <RecordForm
            entity={ENTITIES[form.key]}
            item={form.item}
            data={data}
            onCancel={() => setForm(null)}
            onSaved={(text) => {
              setForm(null);
              setMessage({ tone: "success", text });
              void load();
            }}
          />
        )}
      </Modal>
      <Modal open={Boolean(removing)} onClose={() => setRemoving(null)} title={removing ? `Delete ${ENTITIES[removing.key].name(removing.item)}?` : ""}>
        <p className="text-sm text-slate-700">This cannot be undone.</p>
        <div className="mt-5 flex justify-end gap-2">
          <Btn onClick={() => setRemoving(null)}>Cancel</Btn>
          <Btn tone="danger" busy={busy} onClick={() => void remove()}>Delete</Btn>
        </div>
      </Modal>
    </div>
  );
}

function RecordForm({ entity, item, data, onSaved, onCancel }: {
  entity: Entity<Item>;
  item: Item | null;
  data: Data;
  onSaved: (message: string) => void;
  onCancel: () => void;
}) {
  const [values, setValues] = useState<Record<string, Value>>(() =>
    Object.fromEntries(
      entity.fields.map((f) => {
        const existing = item ? (item as unknown as Record<string, Value>)[f.name] : undefined;
        return [f.name, existing ?? (item ? (f.type === "checkbox" ? false : "") : (f.initial ?? ""))];
      }),
    ),
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (name: string, value: Value) => setValues({ ...values, [name]: value });

  async function save() {
    setBusy(true);
    setError("");
    const body = Object.fromEntries(
      entity.fields.map((f) => {
        const v = values[f.name];
        if (f.type === "number" || (f.type === "select" && typeof f.options?.(data)[0]?.value === "number")) {
          return [f.name, v === "" || v === null ? null : Number(v)];
        }
        return [f.name, typeof v === "string" ? v.trim() || null : v];
      }),
    );
    try {
      await api(item ? `${entity.path}/${item.id}` : entity.path, {
        method: item ? "PUT" : "POST",
        body: entity.toBody ? entity.toBody(body) : body,
      });
      onSaved(item ? "Changes saved." : `${entity.singular[0].toUpperCase()}${entity.singular.slice(1)} added.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "It could not be saved.");
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      {error && <div className="mb-4"><Notice tone="error">{error}</Notice></div>}
      <div className="grid gap-4 sm:grid-cols-2">
        {entity.fields.map((f) =>
          f.type === "checkbox" ? (
            <label key={f.name} className="flex items-start gap-2.5 text-sm sm:col-span-2">
              <input type="checkbox" className="mt-0.5 h-4 w-4 accent-slate-900" checked={Boolean(values[f.name])} onChange={(e) => set(f.name, e.target.checked)} />
              <span>
                <span className="font-medium text-slate-800">{f.label}</span>
                {f.hint && <span className="block text-xs text-slate-600">{f.hint}</span>}
              </span>
            </label>
          ) : (
            <Field key={f.name} label={f.required ? f.label : `${f.label} (optional)`} hint={f.hint} className={f.half ? "" : "sm:col-span-2"}>
              {(id) =>
                f.type === "select" ? (
                  <select id={id} required={f.required} className={controlClass} value={String(values[f.name] ?? "")} onChange={(e) => set(f.name, e.target.value)}>
                    {values[f.name] === "" && <option value="">Choose…</option>}
                    {f.options?.(data).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                  </select>
                ) : (
                  <>
                    <input
                      id={id}
                      type={f.type ?? "text"}
                      required={f.required}
                      min={f.min}
                      max={f.max}
                      list={f.suggestions ? `${id}-list` : undefined}
                      className={controlClass}
                      value={String(values[f.name] ?? "")}
                      onChange={(e) => set(f.name, e.target.value)}
                    />
                    {f.suggestions && <datalist id={`${id}-list`}>{f.suggestions(data).map((s) => <option key={s} value={s} />)}</datalist>}
                  </>
                )
              }
            </Field>
          ),
        )}
      </div>
      <div className="mt-6 flex justify-end gap-2">
        <Btn onClick={onCancel}>Cancel</Btn>
        <Btn type="submit" tone="primary" busy={busy}>Save</Btn>
      </div>
    </form>
  );
}
