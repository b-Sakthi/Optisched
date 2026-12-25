"use client";

import { useEffect, useState } from "react";
import { AcademicDataManagement } from "@/components/AcademicDataManagement";
import { AccountsPanel } from "@/components/admin/AccountsPanel";
import { ComparePanel } from "@/components/admin/ComparePanel";
import { RulesPanel } from "@/components/admin/RulesPanel";
import { TimetableWorkspace } from "@/components/admin/TimetableWorkspace";
import { PortalShell } from "@/components/PortalShell";
import { ReportsPanel } from "@/components/reports/ReportsPanel";
import { TimetableSettings } from "@/components/TimetableSettings";
import { Notice, Panel } from "@/components/ui/kit";
import { fetchSystemStatus } from "@/lib/api";
import type { SystemStatus } from "@/lib/types";

const TITLES = {
  timetable: "Timetable",
  data: "Academic data",
  timings: "Day and period timings",
  rules: "Scheduling rules",
  reports: "Reports",
  compare: "Compare methods",
  accounts: "Accounts",
  system: "System status",
} as const;
type Tab = keyof typeof TITLES;

export default function AdminClientView({ userName, userEmail }: { userName: string; userEmail: string }) {
  const [tab, setTab] = useState<Tab>("timetable");
  const [saved, setSaved] = useState("");

  useEffect(() => {
    // Keep the section in the address, so reload and the back button work
    const read = () => {
      const hash = window.location.hash.slice(1);
      setTab(hash in TITLES ? (hash as Tab) : "timetable");
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  const open = (next: string) => {
    window.location.hash = next;
    window.scrollTo(0, 0);
  };

  return (
    <PortalShell role="admin" userName={userName} userEmail={userEmail} title={TITLES[tab]} activeTab={tab} onTabChange={open}>
      {tab === "timetable" && <TimetableWorkspace onOpenData={() => open("data")} />}
      {tab === "data" && (
        <AcademicDataManagement onNavigateToTimetable={() => open("timetable")} onNavigateToSettings={() => open("timings")} />
      )}
      {tab === "timings" && (
        <div className="space-y-5">
          {saved && <Notice tone="success" onClose={() => setSaved("")}>{saved}</Notice>}
          <TimetableSettings initialSemester={1} onConfigSaved={(semester) => setSaved(`Timings for semester ${semester} saved.`)} />
        </div>
      )}
      {tab === "rules" && <RulesPanel />}
      {tab === "reports" && <ReportsPanel role="admin" />}
      {tab === "compare" && <ComparePanel />}
      {tab === "accounts" && <AccountsPanel currentEmail={userEmail} />}
      {tab === "system" && <SystemPanel />}
    </PortalShell>
  );
}

function SystemPanel() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    fetchSystemStatus().then(setStatus).catch((e: Error) => setError(e.message));
  }, []);
  if (error) return <Notice tone="error">{error}</Notice>;
  if (!status) return <p className="py-20 text-center text-sm text-slate-600">Checking…</p>;
  const a = status.analytics;
  const rows: [string, React.ReactNode][] = [
    ["Service", status.status === "healthy" ? "Running" : status.status],
    ["Version", status.version],
    ["Database", `${status.database.connected ? "Connected" : "Not connected"} (${status.database.engine})`],
    ["Accounts", `${a.total_users}: ${a.admins} administrators, ${a.faculty_users} faculty, ${a.student_users} students`],
    ["Academic records", `${a.sections} sections, ${a.subjects} subjects, ${a.faculty_members} faculty, ${a.rooms} rooms, ${a.course_offerings} weekly requirements`],
    ["Published timetables", a.published_timetables],
  ];
  return (
    <Panel title="System status">
      <dl className="divide-y divide-slate-100 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="grid gap-1 px-5 py-3 sm:grid-cols-[220px_1fr]">
            <dt className="text-slate-600">{label}</dt>
            <dd className="font-medium text-slate-900">{value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}
