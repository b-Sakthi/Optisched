"use client";

import { Save } from "lucide-react";
import { useEffect, useState } from "react";
import { Btn, controlClass, Field, Notice, Panel } from "@/components/ui/kit";
import { api } from "@/lib/api";

type Rules = Record<string, number | boolean>;

const LIMITS: { key: string; label: string; unit: string; hint: string; divide?: number; step?: number; min: number; max: number }[] = [
  { key: "max_day_span_minutes", label: "Longest day on campus", unit: "hours", divide: 60, step: 0.5, min: 0, max: 15, hint: "First class to last class, for students and faculty. 0 switches it off." },
  { key: "max_continuous_minutes", label: "Continuous teaching", unit: "hours", divide: 60, step: 0.5, min: 0, max: 10, hint: "Most a faculty member teaches without a rest. 0 switches it off." },
  { key: "min_rest_minutes", label: "A rest is at least", unit: "minutes", min: 5, max: 120, hint: "A gap this long restarts the count of continuous teaching." },
  { key: "campus_travel_minutes", label: "Travel between campuses", unit: "minutes", min: 0, max: 240, hint: "Kept free when someone changes campus during the day." },
  { key: "default_lab_block", label: "Lab session length", unit: "periods", min: 1, max: 4, hint: "Consecutive periods, unless the course says otherwise." },
  { key: "default_faculty_periods_per_day", label: "Faculty periods per day", unit: "periods", min: 0, max: 12, hint: "Used when a person has no limit of their own. 0 means no limit." },
];

const WEIGHTS: { key: string; label: string; hint: string }[] = [
  { key: "weight_student_gap", label: "No idle periods for students", hint: "Free periods between two classes" },
  { key: "weight_faculty_gap", label: "No idle periods for faculty", hint: "Free periods between two classes" },
  { key: "weight_section_balance", label: "Even days for students", hint: "Avoid one packed day and one empty day" },
  { key: "weight_faculty_balance", label: "Even days for faculty", hint: "Spread teaching over the week" },
  { key: "weight_subject_repeat", label: "Same subject once a day", hint: "Labs count as one session" },
  { key: "weight_campus_switch", label: "Stay on one campus per day", hint: "For students and faculty" },
  { key: "weight_preference", label: "Preferred hours of faculty", hint: "Set in Academic data, Availability" },
  { key: "weight_late_session", label: "Avoid late classes", hint: "Classes ending after the time below" },
  { key: "weight_seat_waste", label: "Rooms that fit the class", hint: "Keep large halls for large classes" },
];

const LEVELS = [[0, "Ignore"], [1, "Slightly"], [3, "Somewhat"], [5, "Important"], [10, "Very important"], [25, "Critical"]] as const;

export function RulesPanel() {
  const [rules, setRules] = useState<Rules | null>(null);
  const [defaults, setDefaults] = useState<Rules>({});
  const [saved, setSaved] = useState("");
  const [message, setMessage] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<{ rules: Rules; defaults: Rules }>("/api/scheduling/rules")
      .then((d) => {
        setRules(d.rules);
        setDefaults(d.defaults);
        setSaved(JSON.stringify(d.rules));
      })
      .catch((e: Error) => setMessage({ tone: "error", text: e.message }));
  }, []);

  if (!rules) {
    return message ? <Notice tone="error">{message.text}</Notice> : <p className="py-20 text-center text-sm text-slate-600">Loading rules…</p>;
  }
  const set = (key: string, value: number | boolean) => setRules({ ...rules, [key]: value });
  const changed = JSON.stringify(rules) !== saved;

  async function save() {
    setBusy(true);
    try {
      await api("/api/scheduling/rules", { method: "PUT", body: rules });
      setSaved(JSON.stringify(rules));
      setMessage({ tone: "success", text: "Rules saved. They apply to the next timetable you generate and to manual changes." });
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof Error ? e.message : "The rules could not be saved." });
    }
    setBusy(false);
  }

  const late = Number(rules.late_after);
  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      {message && <Notice tone={message.tone} onClose={() => setMessage(null)}>{message.text}</Notice>}
      <Panel title="Rules that are never broken" description="A timetable that breaks one of these is rejected, together with double bookings, room size, lab type, qualifications and unavailable hours.">
        <div className="grid gap-x-8 gap-y-5 p-5 sm:grid-cols-2 lg:grid-cols-3">
          {LIMITS.map((l) => (
            <Field key={l.key} label={l.label} hint={l.hint}>
              {(id) => (
                <div className="flex items-center gap-2">
                  <input
                    id={id}
                    type="number"
                    required
                    min={l.min}
                    max={l.max}
                    step={l.step ?? 1}
                    className={`${controlClass} max-w-24 tabular-nums`}
                    value={Number(rules[l.key]) / (l.divide ?? 1)}
                    onChange={(e) => set(l.key, Math.round(Number(e.target.value) * (l.divide ?? 1)))}
                  />
                  <span className="text-sm text-slate-600">{l.unit}</span>
                </div>
              )}
            </Field>
          ))}
          <label className="flex items-start gap-2.5 text-sm">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 accent-slate-900"
              checked={Boolean(rules.keep_sections_on_home_campus)}
              onChange={(e) => set("keep_sections_on_home_campus", e.target.checked)}
            />
            <span>
              <span className="font-medium text-slate-800">Keep sections on their home campus</span>
              <span className="mt-0.5 block text-xs text-slate-600">Rooms on another campus are used only if no suitable room exists at home.</span>
            </span>
          </label>
        </div>
      </Panel>

      <Panel title="What makes a timetable good" description="The optimiser weighs these against each other. Raise what matters most to your college.">
        <div className="divide-y divide-slate-100">
          {WEIGHTS.map((w) => {
            const value = Number(rules[w.key]);
            const known = LEVELS.some(([v]) => v === value);
            return (
              <Field key={w.key} label={w.label} hint={w.hint} className="grid items-center gap-x-6 px-5 py-3 sm:grid-cols-[1fr_200px] [&>label]:mb-0 [&>p]:mt-0 [&>p]:sm:col-start-1 [&>p]:sm:row-start-2">
                {(id) => (
                  <select id={id} className={`${controlClass} sm:row-span-2`} value={value} onChange={(e) => set(w.key, Number(e.target.value))}>
                    {!known && <option value={value}>Custom ({value})</option>}
                    {LEVELS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
                  </select>
                )}
              </Field>
            );
          })}
          <Field label="Late means after" className="flex items-center justify-between gap-6 px-5 py-3 [&>label]:mb-0">
            {(id) => (
              <input
                id={id}
                type="time"
                required
                className={`${controlClass} max-w-[200px]`}
                value={`${String(Math.floor(late / 60)).padStart(2, "0")}:${String(late % 60).padStart(2, "0")}`}
                onChange={(e) => {
                  const [h, m] = e.target.value.split(":").map(Number);
                  if (!Number.isNaN(h)) set("late_after", h * 60 + m);
                }}
              />
            )}
          </Field>
        </div>
      </Panel>
      <div className="flex flex-wrap gap-2">
        <Btn type="submit" tone="primary" icon={Save} busy={busy} disabled={!changed}>Save rules</Btn>
        <Btn onClick={() => setRules({ ...defaults })}>Use recommended values</Btn>
      </div>
    </form>
  );
}
