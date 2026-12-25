"use client";

import { useEffect, useState } from "react";
import { PortalShell } from "@/components/PortalShell";
import { ReportsPanel } from "@/components/reports/ReportsPanel";
import { PersonalTimetable } from "@/components/timetable/PersonalTimetable";
import { controlClass, Empty, Field, Notice, Panel } from "@/components/ui/kit";
import { api } from "@/lib/api";
import type { FacultyMember } from "@/lib/types";

export default function FacultyClientView({ userName, userEmail, userRole, facultyId }: {
  userName: string;
  userEmail: string;
  userRole: "admin" | "faculty" | "student";
  facultyId: number | null;
}) {
  const [tab, setTab] = useState("schedule");
  const [people, setPeople] = useState<FacultyMember[]>([]);
  const [chosen, setChosen] = useState<number | null>(facultyId);
  const [error, setError] = useState("");
  const isAdmin = userRole === "admin";

  useEffect(() => {
    if (!isAdmin) return;
    api<FacultyMember[]>("/api/faculty")
      .then((list) => {
        setPeople(list);
        setChosen((c) => c ?? list[0]?.id ?? null);
      })
      .catch((e: Error) => setError(e.message));
  }, [isAdmin]);

  const name = people.find((p) => p.id === chosen)?.name ?? userName;
  return (
    <PortalShell
      role="faculty"
      userName={userName}
      userEmail={userEmail}
      title={tab === "schedule" ? "My timetable" : "Rooms and colleagues"}
      userIsAdmin={isAdmin}
      activeTab={tab}
      onTabChange={setTab}
    >
      {error && <Notice tone="error">{error}</Notice>}
      {tab === "schedule" ? (
        <div className="space-y-5">
          {isAdmin && people.length > 0 && (
            <Field label="Show the timetable of" hint="Only administrators can switch person" className="max-w-sm">
              {(id) => (
                <select id={id} className={controlClass} value={chosen ?? ""} onChange={(e) => setChosen(Number(e.target.value))}>
                  {people.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.department})</option>)}
                </select>
              )}
            </Field>
          )}
          {chosen ? (
            <PersonalTimetable
              query={`faculty_id=${chosen}`}
              view="faculty"
              name={name}
              emptyText="Your classes will appear here as soon as a timetable that includes you is published."
            />
          ) : (
            <Panel>
              <Empty title="Your sign-in is not linked to a faculty record">
                Ask the timetable office to put {userEmail || "your email address"} on your record under Academic data, Faculty.
              </Empty>
            </Panel>
          )}
        </div>
      ) : (
        <ReportsPanel role="faculty" />
      )}
    </PortalShell>
  );
}
