"use client";

import { Sparkles, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Btn, controlClass, Field, Notice, Panel } from "@/components/ui/kit";
import { api } from "@/lib/api";
import type { AlgorithmInfo, Job, Section, TimetableDocument } from "@/lib/types";

type Scope = "university" | "department" | "semester" | "class";

const SCOPES: { value: Scope; label: string }[] = [
  { value: "university", label: "Whole university" },
  { value: "department", label: "One department" },
  { value: "semester", label: "One semester of a department" },
  { value: "class", label: "One section" },
];

export function GeneratePanel({ sections, onDone, onClose }: {
  sections: Section[];
  onDone: (document: TimetableDocument) => void;
  onClose?: () => void;
}) {
  const departments = [...new Set(sections.map((s) => s.department))].sort();
  const [scope, setScope] = useState<Scope>("university");
  const [department, setDepartment] = useState(departments[0] ?? "");
  const semesters = [...new Set(sections.filter((s) => s.department === department).map((s) => s.semester))].sort((a, b) => a - b);
  const [semester, setSemester] = useState<number>(semesters[0] ?? 1);
  const [classId, setClassId] = useState(String(sections[0]?.id ?? ""));
  const [algorithm, setAlgorithm] = useState("auto");
  const [seconds, setSeconds] = useState(30);
  const [algorithms, setAlgorithms] = useState<AlgorithmInfo[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [stopping, setStopping] = useState(false);
  const [error, setError] = useState("");
  const done = useRef(onDone);

  useEffect(() => {
    done.current = onDone;
  });
  useEffect(() => {
    api<AlgorithmInfo[]>("/api/scheduling/algorithms").then(setAlgorithms).catch(() => setAlgorithms([]));
  }, []);

  const jobId = job && (job.status === "queued" || job.status === "running") ? job.id : null;
  useEffect(() => {
    if (!jobId) return;
    let misses = 0;
    const timer = setInterval(async () => {
      try {
        const next = await api<Job>(`/api/timetable/jobs/${jobId}`);
        misses = 0;
        setJob(next);
        if (next.status === "done" && next.result) done.current(next.result);
        if (next.status === "failed") setError(next.error ?? "The run failed.");
      } catch (e) {
        if (++misses > 5) {
          clearInterval(timer);
          setJob(null);
          setError(e instanceof Error ? e.message : "Lost contact with the server.");
        }
      }
    }, 700);
    return () => clearInterval(timer);
  }, [jobId]);

  async function start() {
    setError("");
    setStopping(false);
    try {
      setJob(
        await api<Job>("/api/timetable/jobs", {
          method: "POST",
          body: {
            scope,
            department: scope === "department" || scope === "semester" ? department : null,
            semester: scope === "semester" ? semester : null,
            class_id: scope === "class" ? Number(classId) : null,
            algorithm,
            max_time_seconds: seconds,
          },
        }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "The run could not start.");
    }
  }

  if (jobId && job) {
    const share = Math.min(100, (100 * job.elapsed_seconds) / job.budget_seconds);
    return (
      <Panel title="Generating the timetable">
        <div className="space-y-5 p-5">
          <div>
            <div className="mb-1.5 flex justify-between text-sm">
              <span className="font-medium text-slate-900">{job.phase}</span>
              <span className="text-slate-600 tabular-nums">
                {Math.round(job.elapsed_seconds)} of {job.budget_seconds} s
              </span>
            </div>
            <div
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(share)}
              aria-label="Time used"
              className="h-2 overflow-hidden rounded-full bg-slate-200"
            >
              <div className="h-full rounded-full bg-slate-900 transition-[width] duration-700" style={{ width: `${share}%` }} />
            </div>
          </div>
          <p className="text-sm text-slate-700" aria-live="polite">
            {job.hard_violations === null
              ? "Reading sections, faculty, rooms and rules…"
              : job.hard_violations > 0
                ? `${job.hard_violations} conflict${job.hard_violations === 1 ? "" : "s"} left to remove.`
                : `Conflict-free. Now making it better: penalty ${job.soft_penalty} (lower is better).`}
          </p>
          <Btn
            icon={Square}
            busy={stopping}
            onClick={() => {
              setStopping(true);
              void api(`/api/timetable/jobs/${jobId}/stop`, { method: "POST" }).catch(() => setStopping(false));
            }}
          >
            {job.hard_violations === 0 ? "Stop and keep this one" : "Stop"}
          </Btn>
        </div>
      </Panel>
    );
  }

  return (
    <Panel
      title="Generate a timetable"
      description="Published timetables of other sections are respected, so nothing is double-booked."
      actions={onClose && <Btn onClick={onClose}>Cancel</Btn>}
    >
      <form
        className="space-y-5 p-5"
        onSubmit={(e) => {
          e.preventDefault();
          void start();
        }}
      >
        {error && <Notice tone="error" onClose={() => setError("")}>{error}</Notice>}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Generate for">
            {(id) => (
              <select id={id} className={controlClass} value={scope} onChange={(e) => setScope(e.target.value as Scope)}>
                {SCOPES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
              </select>
            )}
          </Field>
          {(scope === "department" || scope === "semester") && (
            <Field label="Department">
              {(id) => (
                <select
                  id={id}
                  className={controlClass}
                  value={department}
                  onChange={(e) => {
                    setDepartment(e.target.value);
                    const first = sections.filter((s) => s.department === e.target.value).map((s) => s.semester);
                    setSemester(Math.min(...first));
                  }}
                >
                  {departments.map((d) => <option key={d}>{d}</option>)}
                </select>
              )}
            </Field>
          )}
          {scope === "semester" && (
            <Field label="Semester">
              {(id) => (
                <select id={id} className={controlClass} value={semester} onChange={(e) => setSemester(Number(e.target.value))}>
                  {semesters.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              )}
            </Field>
          )}
          {scope === "class" && (
            <Field label="Section">
              {(id) => (
                <select id={id} className={controlClass} value={classId} onChange={(e) => setClassId(e.target.value)}>
                  {sections.map((s) => (
                    <option key={s.id} value={s.id}>{s.name} ({s.department}, semester {s.semester})</option>
                  ))}
                </select>
              )}
            </Field>
          )}
          <Field label="Method">
            {(id) => (
              <select id={id} className={controlClass} value={algorithm} onChange={(e) => setAlgorithm(e.target.value)}>
                {(algorithms.length ? algorithms : [{ key: "auto", name: "Automatic (recommended)" }]).map((a) => (
                  <option key={a.key} value={a.key}>{a.name}</option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Time limit" hint="More time gives a better timetable. You can stop early.">
            {(id) => (
              <select id={id} className={controlClass} value={seconds} onChange={(e) => setSeconds(Number(e.target.value))}>
                {[[10, "10 seconds"], [30, "30 seconds"], [60, "1 minute"], [180, "3 minutes"], [600, "10 minutes"]].map(
                  ([value, label]) => <option key={value} value={value}>{label}</option>,
                )}
              </select>
            )}
          </Field>
        </div>
        <p className="max-w-prose text-sm text-slate-600">
          {algorithms.find((a) => a.key === algorithm)?.description}
        </p>
        <Btn type="submit" tone="primary" icon={Sparkles} disabled={sections.length === 0}>Generate</Btn>
      </form>
    </Panel>
  );
}
