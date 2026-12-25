"use client";

import { Download, FlaskConical } from "lucide-react";
import { useEffect, useState } from "react";
import { Btn, controlClass, DataTable, Field, Notice, Panel, Td } from "@/components/ui/kit";
import { api } from "@/lib/api";
import type { AlgorithmInfo, Job, Section } from "@/lib/types";
import { cn } from "@/lib/utils";

type Run = {
  algorithm: string; name: string; run: number; status: string; hard_violations: number; soft_penalty: number;
  seconds: number; seconds_to_legal: number | null; iterations: number; history: [number, number, number][];
};
type Result = { sessions: number; sections: number; faculty: number; rooms: number; seconds_per_run: number; runs: Run[] };

const INK: Record<string, string> = { hybrid: "#0f172a", cpsat: "#0072b2", annealing: "#b45309", genetic: "#be185d", greedy: "#64748b" };
const median = (values: number[]) => {
  const s = [...values].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

export function ComparePanel() {
  const [algorithms, setAlgorithms] = useState<AlgorithmInfo[]>([]);
  const [chosen, setChosen] = useState<string[]>(["greedy", "genetic", "annealing", "cpsat", "hybrid"]);
  const [departments, setDepartments] = useState<string[]>([]);
  const [department, setDepartment] = useState("");
  const [seconds, setSeconds] = useState(10);
  const [runs, setRuns] = useState(3);
  const [job, setJob] = useState<Job<Result> | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api<AlgorithmInfo[]>("/api/scheduling/algorithms"), api<Section[]>("/api/sections")])
      .then(([a, s]) => {
        setAlgorithms(a.filter((x) => x.key !== "auto"));
        setDepartments([...new Set(s.filter((x) => x.is_active).map((x) => x.department))].sort());
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const active = job && (job.status === "queued" || job.status === "running") ? job.id : null;
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => {
      api<Job<Result>>(`/api/timetable/jobs/${active}`)
        .then((next) => {
          setJob(next);
          if (next.status === "failed") setError(next.error ?? "The comparison failed.");
        })
        .catch((e: Error) => {
          clearInterval(timer);
          setJob(null);
          setError(e.message);
        });
    }, 1000);
    return () => clearInterval(timer);
  }, [active]);

  async function start() {
    setError("");
    try {
      setJob(await api<Job<Result>>("/api/timetable/compare", {
        method: "POST",
        body: {
          scope: department ? "department" : "university", department: department || null,
          max_time_seconds: seconds, runs, algorithms: chosen, respect_published: false,
        },
      }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "The comparison could not start.");
    }
  }

  const result = job?.status === "done" ? job.result : null;
  const total = seconds * runs * chosen.filter((c) => c !== "greedy").length;
  return (
    <div className="space-y-5">
      {error && <Notice tone="error" onClose={() => setError("")}>{error}</Notice>}
      <Panel title="Compare methods on your data" description="Every method gets the same data, the same rules, the same scoring and the same time. Nothing is published.">
        <div className="space-y-5 p-5">
          <fieldset disabled={Boolean(active)} className="space-y-5">
            <div>
              <p className="mb-2 text-sm font-medium text-slate-800">Methods</p>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {algorithms.map((a) => (
                  <label key={a.key} className="flex items-start gap-2.5 rounded-md border border-slate-200 p-3 text-sm has-checked:border-slate-500 has-checked:bg-slate-50">
                    <input
                      type="checkbox"
                      className="mt-0.5 h-4 w-4 accent-slate-900"
                      checked={chosen.includes(a.key)}
                      onChange={(e) => setChosen(e.target.checked ? [...chosen, a.key] : chosen.filter((c) => c !== a.key))}
                    />
                    <span>
                      <span className="font-medium text-slate-900">{a.name}</span>
                      <span className="mt-0.5 block text-xs text-slate-600">{a.description}</span>
                    </span>
                  </label>
                ))}
              </div>
            </div>
            <div className="grid max-w-3xl gap-4 sm:grid-cols-3">
              <Field label="Data">
                {(id) => (
                  <select id={id} className={controlClass} value={department} onChange={(e) => setDepartment(e.target.value)}>
                    <option value="">Whole university</option>
                    {departments.map((d) => <option key={d}>{d}</option>)}
                  </select>
                )}
              </Field>
              <Field label="Time for each run">
                {(id) => (
                  <select id={id} className={controlClass} value={seconds} onChange={(e) => setSeconds(Number(e.target.value))}>
                    {[5, 10, 30, 60].map((s) => <option key={s} value={s}>{s} seconds</option>)}
                  </select>
                )}
              </Field>
              <Field label="Repeats" hint="Random methods vary, so repeat them.">
                {(id) => (
                  <select id={id} className={controlClass} value={runs} onChange={(e) => setRuns(Number(e.target.value))}>
                    {[1, 3, 5, 10].map((r) => <option key={r} value={r}>{r}</option>)}
                  </select>
                )}
              </Field>
            </div>
          </fieldset>
          <div className="flex flex-wrap items-center gap-4">
            <Btn tone="primary" icon={FlaskConical} busy={Boolean(active)} disabled={chosen.length === 0} onClick={() => void start()}>
              {active ? "Comparing" : "Start comparison"}
            </Btn>
            <p className="text-sm text-slate-600 tabular-nums" aria-live="polite">
              {active && job ? `${job.phase}. ${Math.round(job.elapsed_seconds)} of about ${job.budget_seconds} s.` : `Takes about ${total < 90 ? `${total} seconds` : `${Math.ceil(total / 60)} minutes`}.`}
            </p>
          </div>
        </div>
      </Panel>
      {result && <Results result={result} />}
    </div>
  );
}

function Results({ result }: { result: Result }) {
  const groups = [...new Set(result.runs.map((r) => r.algorithm))].map((key) => {
    const runs = result.runs.filter((r) => r.algorithm === key);
    const legal = runs.filter((r) => r.hard_violations === 0);
    return {
      key, name: runs[0].name, runs, legal: legal.length,
      penalty: legal.length ? median(legal.map((r) => r.soft_penalty)) : null,
      best: legal.length ? Math.min(...legal.map((r) => r.soft_penalty)) : null,
      worst: legal.length ? Math.max(...legal.map((r) => r.soft_penalty)) : null,
      firstLegal: legal.length ? median(legal.map((r) => r.seconds_to_legal ?? r.seconds)) : null,
      seconds: median(runs.map((r) => r.seconds)),
    };
  }).sort((a, b) => (a.penalty ?? Infinity) - (b.penalty ?? Infinity));
  const largest = Math.max(1, ...groups.map((g) => g.penalty ?? 0));

  function csv() {
    const head = "method,run,status,hard_violations,penalty,seconds,seconds_to_conflict_free,iterations";
    const lines = result.runs.map((r) => [r.algorithm, r.run, r.status, r.hard_violations, r.soft_penalty, r.seconds, r.seconds_to_legal ?? "", r.iterations].join(","));
    const url = URL.createObjectURL(new Blob([[head, ...lines].join("\n")], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "optisched-comparison.csv";
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <Panel
      title="Results"
      description={`${result.sessions} weekly sessions, ${result.sections} sections, ${result.faculty} faculty, ${result.rooms} rooms, ${result.seconds_per_run} s per run. Median of the conflict-free runs; a lower penalty is better.`}
      actions={<Btn icon={Download} onClick={csv}>All runs (CSV)</Btn>}
    >
      <DataTable head={["Method", "Penalty (median)", "Best to worst", "Conflict-free runs", "Conflict-free after", "Run time"]}>
        {groups.map((g) => (
          <tr key={g.key}>
            <Td className="font-medium">{g.name}</Td>
            <Td className="min-w-56">
              {g.penalty === null ? "None found" : (
                <span className="flex items-center gap-3">
                  <span className="w-12 text-right font-semibold">{g.penalty}</span>
                  <span className="h-3 flex-1">
                    <span className={cn("block h-3 rounded-r", g.key === "hybrid" ? "bg-slate-900" : "bg-slate-400")} style={{ width: `${Math.max(1, (100 * g.penalty) / largest)}%` }} />
                  </span>
                </span>
              )}
            </Td>
            <Td>{g.best === null ? "–" : `${g.best} to ${g.worst}`}</Td>
            <Td>{g.legal} of {g.runs.length}</Td>
            <Td>{g.firstLegal === null ? "–" : `${g.firstLegal.toFixed(1)} s`}</Td>
            <Td>{g.seconds.toFixed(1)} s</Td>
          </tr>
        ))}
      </DataTable>
      <Convergence result={result} />
    </Panel>
  );
}

/** Best penalty found so far, over time, for the first run of each method. */
function Convergence({ result }: { result: Result }) {
  const series = result.runs
    .filter((r) => r.run === 1 && r.algorithm !== "greedy")
    .map((r) => ({ key: r.algorithm, name: r.name, end: r.seconds, points: r.history.filter(([, hard]) => hard === 0).map(([t, , soft]) => [t, soft] as const) }))
    .filter((s) => s.points.length > 0);
  if (series.length < 2) return null;
  const W = 820, H = 300, L = 54, R = 170, T = 16, B = 36;
  const maxT = Math.max(...series.map((s) => s.end));
  // Scale to the results, not to the very poor first solutions, which would flatten the chart
  const greedy = result.runs.find((r) => r.algorithm === "greedy")?.soft_penalty;
  const highest = Math.max(1, greedy ?? 0, ...series.map((s) => s.points[s.points.length - 1][1]));
  const magnitude = 10 ** Math.floor(Math.log10(highest / 4));
  const step = [1, 2, 2.5, 5, 10].map((f) => f * magnitude).find((v) => v * 4 >= highest) ?? highest / 4;
  const top = step * 4;
  const x = (t: number) => L + ((W - L - R) * t) / maxT;
  const y = (v: number) => T + (H - T - B) * (1 - Math.min(v, top) / top);
  const labels = series
    .map((s) => ({ ...s, last: s.points[s.points.length - 1][1] }))
    .sort((a, b) => a.last - b.last)
    .reverse();
  // Labels at the right edge, pushed down where they would overlap
  const placed = labels.reduce<((typeof labels)[number] & { at: number })[]>((done, s) => {
    const above = done[done.length - 1]?.at ?? -Infinity;
    return [...done, { ...s, at: Math.max(y(s.last), above + 16) }];
  }, []);
  const ticks = [0, 1, 2, 3, 4].map((n) => n * step);
  return (
    <figure className="border-t border-slate-200 p-5">
      <figcaption className="mb-2 text-sm font-medium text-slate-900">How quickly each method improves (first run)</figcaption>
      <div className="overflow-x-auto">
        <svg viewBox={`0 0 ${W} ${H}`} className="min-w-[640px] text-slate-600" role="img" aria-label="Penalty of the best conflict-free timetable over time for each method">
          {ticks.map((v) => (
            <g key={v}>
              <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="#e2e8f0" />
              <text x={L - 8} y={y(v) + 4} textAnchor="end" fontSize="12" fill="currentColor">{v}</text>
            </g>
          ))}
          {[0, 0.5, 1].map((f) => (
            <text key={f} x={x(maxT * f)} y={H - 12} textAnchor={f === 1 ? "end" : f ? "middle" : "start"} fontSize="12" fill="currentColor">{Math.round(maxT * f * 10) / 10} s</text>
          ))}
          {placed.map((s) => {
            const path = s.points.map(([t, v], i) => (i ? `H${x(t).toFixed(1)}V${y(v).toFixed(1)}` : `M${x(t).toFixed(1)},${y(v).toFixed(1)}`)).join("") + `H${x(s.end).toFixed(1)}`;
            return (
              <g key={s.key}>
                <path d={path} fill="none" stroke={INK[s.key]} strokeWidth={s.key === "hybrid" ? 3 : 2} />
                <text x={W - R + 10} y={s.at + 4} fontSize="12" fontWeight={s.key === "hybrid" ? 700 : 500} fill={INK[s.key]}>{s.name} {s.last}</text>
              </g>
            );
          })}
        </svg>
      </div>
      <p className="mt-1 text-xs text-slate-600">Penalty of the best conflict-free timetable so far. Early values above {top} are cut off.</p>
    </figure>
  );
}
