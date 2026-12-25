"use client";

import { useEffect, useState } from "react";
import { PortalShell } from "@/components/PortalShell";
import { PersonalTimetable } from "@/components/timetable/PersonalTimetable";
import { controlClass, Empty, Field, Notice, Panel } from "@/components/ui/kit";
import { api } from "@/lib/api";
import type { Section } from "@/lib/types";

const REMEMBER = "optisched_section";

export default function StudentClientView({ userName, userEmail, userRole }: {
  userName: string;
  userEmail: string;
  userRole?: string;
}) {
  const [sections, setSections] = useState<Section[] | null>(null);
  const [chosen, setChosen] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api<Section[]>("/api/sections")
      .then((list) => {
        const active = list.filter((s) => s.is_active);
        setSections(active);
        let saved: string | null = null;
        try {
          saved = localStorage.getItem(REMEMBER);
        } catch {
          // storage can be blocked; the choice is then simply not remembered
        }
        if (saved && active.some((s) => String(s.id) === saved)) setChosen(saved);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const section = sections?.find((s) => String(s.id) === chosen);
  const departments = [...new Set(sections?.map((s) => s.department))].sort();
  return (
    <PortalShell role="student" userName={userName} userEmail={userEmail} title="My timetable" userIsAdmin={userRole === "admin"}>
      <div className="space-y-5">
        {error && <Notice tone="error">{error}</Notice>}
        <Field label="My section" hint="Remembered on this device" className="max-w-sm">
          {(id) => (
            <select
              id={id}
              className={controlClass}
              value={chosen}
              onChange={(e) => {
                setChosen(e.target.value);
                try {
                  localStorage.setItem(REMEMBER, e.target.value);
                } catch {
                  // see above
                }
              }}
            >
              <option value="" disabled>Choose your section</option>
              {departments.map((d) => (
                <optgroup key={d} label={d}>
                  {sections?.filter((s) => s.department === d).map((s) => <option key={s.id} value={s.id}>{s.name} (semester {s.semester})</option>)}
                </optgroup>
              ))}
            </select>
          )}
        </Field>
        {section ? (
          <PersonalTimetable
            query={`class_id=${section.id}`}
            view="section"
            name={section.name}
            emptyText="It will appear here as soon as your department publishes it."
          />
        ) : (
          sections && <Panel><Empty title="Choose your section to see its timetable" /></Panel>
        )}
      </div>
    </PortalShell>
  );
}
