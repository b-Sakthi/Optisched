"use client";

import { Download, History, Pencil, Printer, Send, Sparkles, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ClassDetails, MovePanel } from "@/components/admin/ClassPanel";
import { GeneratePanel } from "@/components/admin/GeneratePanel";
import { TimetableViewer } from "@/components/timetable/TimetableViewer";
import { Btn, controlClass, DataTable, Empty, Field, Modal, Notice, Panel, Stat, Td } from "@/components/ui/kit";
import { api, downloadFile } from "@/lib/api";
import { friendlyDate, type Session } from "@/lib/timetable";
import type {
  DraftSummary, LiveTimetable, PublishedTimetable, Quality, Section, Term, TimetableDocument, ValidationReport,
} from "@/lib/types";

type Message = { tone: "success" | "error" | "warning"; text: string } | null;

export function TimetableWorkspace({ onOpenData }: { onOpenData: () => void }) {
  const [sections, setSections] = useState<Section[] | null>(null);
  const [live, setLive] = useState<LiveTimetable | null>(null);
  const [draft, setDraft] = useState<TimetableDocument | null>(null);
  const [generating, setGenerating] = useState(false);
  const [selected, setSelected] = useState<Session | null>(null);
  const [moving, setMoving] = useState<Session | null>(null);
  const [message, setMessage] = useState<Message>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [publishOpen, setPublishOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const fail = useCallback(
    (e: unknown) => setMessage({ tone: "error", text: e instanceof Error ? e.message : "Something went wrong." }),
    [],
  );

  const loadLive = useCallback(async () => {
    try {
      const [list, current] = await Promise.all([
        api<Section[]>("/api/sections"),
        api<LiveTimetable>("/api/timetable/live"),
      ]);
      setSections(list.filter((s) => s.is_active));
      setLive(current);
    } catch (e) {
      setSections([]);
      fail(e);
    }
  }, [fail]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- state is set after the request resolves
    void loadLive();
  }, [loadLive]);

  if (sections === null) {
    return <p className="py-20 text-center text-sm text-slate-600">Loading timetables…</p>;
  }
  if (sections.length === 0) {
    return (
      <Panel>
        <Empty
          title="Start with your college data"
          action={<Btn tone="primary" onClick={onOpenData}>Add academic data</Btn>}
        >
          Import sections, subjects, faculty, rooms and weekly requirements from Excel, or load the demo
          university to look around.
        </Empty>
      </Panel>
    );
  }

  async function saveMove(schedule: TimetableDocument["schedule"], validation: ValidationReport, quality: Quality) {
    if (!draft) return;
    const label = moving?.codes.join(" / ");
    setDraft({ ...draft, schedule, validation, quality, edited: true });
    setMoving(null);
    setMessage(
      validation.is_valid
        ? { tone: "success", text: `${label} moved. The draft is saved and still conflict-free.` }
        : { tone: "warning", text: `${label} moved, but the draft now has ${validation.total_clashes} conflict(s).` },
    );
    try {
      await api(`/api/timetable/drafts/${draft.draft_id}`, { method: "PUT", body: { schedule } });
    } catch (e) {
      fail(e);
    }
  }

  async function editCopy() {
    setBusy(true);
    try {
      setDraft(await api<TimetableDocument>("/api/timetable/drafts/from-live", { method: "POST" }));
      setMessage({ tone: "success", text: "This is an editable copy. Select a class to move it, then publish." });
    } catch (e) {
      fail(e);
    }
    setBusy(false);
  }

  async function publish(title: string, effectiveFrom: string) {
    if (!draft) return;
    setBusy(true);
    try {
      const result = await api<{ version: number; warnings: string[] }>("/api/timetable/publish", {
        method: "POST",
        body: {
          title,
          effective_from: effectiveFrom || null,
          scope: draft.scope,
          class_id: draft.class_id ?? null,
          department: draft.department ?? null,
          semester: draft.semester ?? null,
          working_hours: draft.working_hours,
          solver_status: draft.solver_status,
          solve_time_seconds: draft.solve_time_seconds,
          schedule: draft.schedule,
          notes: draft.notes,
          algorithm: draft.algorithm,
          quality: draft.quality,
        },
      });
      if (draft.draft_id) await api(`/api/timetable/drafts/${draft.draft_id}`, { method: "DELETE" }).catch(() => null);
      setDraft(null);
      setPublishOpen(false);
      await loadLive();
      setMessage({
        tone: "success",
        text: `Published as version ${result.version}. Faculty and students see it now.${result.warnings.length ? ` Note: ${result.warnings[0]}.` : ""}`,
      });
    } catch (e) {
      setPublishOpen(false);
      fail(e);
    } finally {
      setBusy(false);
    }
  }

  const rows = draft?.schedule ?? live?.schedule ?? [];
  const showGenerate = generating || (!draft && rows.length === 0);
  const problems = Object.values(draft?.validation?.details ?? {}).flat();

  return (
    <div className="space-y-5">
      {message && <Notice tone={message.tone} onClose={() => setMessage(null)}>{message.text}</Notice>}

      {showGenerate ? (
        <GeneratePanel
          sections={sections}
          onClose={rows.length ? () => setGenerating(false) : undefined}
          onDone={(document) => {
            setDraft(document);
            setGenerating(false);
            setMessage(null);
          }}
        />
      ) : moving && draft ? (
        <MovePanel
          schedule={draft.schedule}
          session={moving}
          onCancel={() => setMoving(null)}
          onDone={(r) => void saveMove(r.schedule, r.validation, r.quality)}
        />
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-xl font-semibold tracking-tight text-slate-900">
                {draft ? draft.title : "Published timetable"}
              </h2>
              <p className="mt-0.5 text-sm text-slate-600">
                {draft
                  ? `Draft${draft.edited ? ", changed by hand" : ""}. Only administrators can see it until you publish.`
                  : `In force since ${friendlyDate(live?.effective_from ?? live?.published_at)}. Faculty and students see this version.`}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Btn icon={History} onClick={() => setHistoryOpen(true)}>Drafts and versions</Btn>
              <Btn icon={Sparkles} onClick={() => setGenerating(true)} tone={draft ? "secondary" : "primary"}>
                Generate new
              </Btn>
              {!draft && (
                <Btn icon={Pencil} busy={busy} onClick={() => void editCopy()}>Make corrections</Btn>
              )}
              {draft && (
                <Btn tone="publish" icon={Send} disabled={draft.validation?.is_valid === false} onClick={() => setPublishOpen(true)}>
                  Publish
                </Btn>
              )}
            </div>
          </div>

          {draft?.quality && <QualityStrip document={draft} quality={draft.quality} />}
          {problems.length > 0 && (
            <Notice tone="warning">
              <p className="font-medium">Fix these before publishing</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {problems.slice(0, 8).map((p) => <li key={p}>{p}</li>)}
              </ul>
              {problems.length > 8 && <p className="mt-1">and {problems.length - 8} more.</p>}
            </Notice>
          )}

          <Panel>
            <TimetableViewer
              rows={rows}
              onSelect={setSelected}
              toolbar={
                <>
                  <Btn icon={Printer} onClick={() => window.print()}>Print</Btn>
                  <Btn
                    icon={Download}
                    onClick={() =>
                      void (draft
                        ? downloadFile("/api/timetable/export.xlsx", "timetable.xlsx", { schedule: draft.schedule, title: draft.title })
                        : downloadFile("/api/timetable/live.xlsx", "timetable.xlsx")
                      ).catch(fail)
                    }
                  >
                    Excel
                  </Btn>
                </>
              }
            />
          </Panel>
          {draft && draft.notes.length > 0 && (
            <details className="text-sm text-slate-600">
              <summary className="cursor-pointer font-medium text-slate-800">How this timetable was made</summary>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {draft.notes.map((n) => <li key={n}>{n}</li>)}
              </ul>
            </details>
          )}
        </>
      )}

      <ClassDetails
        session={selected}
        editable={Boolean(draft)}
        onClose={() => setSelected(null)}
        onMove={() => {
          setMoving(selected);
          setSelected(null);
          setMessage(null);
        }}
      />
      <PublishDialog
        key={draft?.draft_id}
        open={publishOpen}
        busy={busy}
        document={draft}
        first={!live?.schedule.length}
        onClose={() => setPublishOpen(false)}
        onPublish={(title, from) => void publish(title, from)}
      />
      <Modal open={historyOpen} onClose={() => setHistoryOpen(false)} title="Drafts and versions" wide>
        <HistoryList
          onOpenDraft={(document) => {
            setDraft(document);
            setGenerating(false);
            setHistoryOpen(false);
            setMessage(null);
          }}
          onChanged={(text) => {
            setHistoryOpen(false);
            setDraft(null);
            setMessage({ tone: "success", text });
            void loadLive();
          }}
          onDeleted={(id) => draft?.draft_id === id && setDraft(null)}
        />
      </Modal>
    </div>
  );
}

function QualityStrip({ document, quality }: { document: TimetableDocument; quality: Quality }) {
  const count = (key: string) => quality.soft.find((s) => s.key === key)?.count ?? 0;
  const conflicts = document.validation?.total_clashes ?? 0;
  return (
    <section aria-label="Quality of this timetable" className="rounded-lg border border-slate-200 bg-white">
      <dl className="grid grid-cols-2 divide-slate-200 sm:grid-cols-3 lg:grid-cols-5 lg:divide-x">
        <Stat
          label="Conflicts"
          value={conflicts}
          tone={conflicts === 0 ? "good" : "bad"}
          detail={conflicts === 0 ? "Checked independently" : "See the list below"}
        />
        <Stat label="Idle periods, students" value={count("student_gaps")} detail={`${document.sections_scheduled} sections, whole week`} />
        <Stat label="Idle periods, faculty" value={count("faculty_gaps")} detail="Whole week" />
        <Stat
          label="Seats filled"
          value={quality.seat_use_percent === null ? "–" : `${quality.seat_use_percent}%`}
          detail={`${quality.rooms_used} of ${quality.rooms_available} rooms used`}
        />
        <Stat
          label="Penalty"
          value={quality.soft_penalty}
          detail={document.solver_status === "optimal" && !document.edited ? "Proven to be the best possible" : "Lower is better"}
        />
      </dl>
      <details className="border-t border-slate-200 px-5 py-3 text-sm">
        <summary className="cursor-pointer font-medium text-slate-800">What the penalty is made of</summary>
        <ul className="mt-3 grid gap-x-8 gap-y-1.5 sm:grid-cols-2 lg:grid-cols-3">
          {quality.soft.map((s) => (
            <li key={s.key} className="flex justify-between gap-3 text-slate-700">
              <span>{s.label}</span>
              <span className="font-medium text-slate-900 tabular-nums">{s.count}</span>
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

function PublishDialog({ open, busy, document, first, onClose, onPublish }: {
  open: boolean;
  busy: boolean;
  document: TimetableDocument | null;
  first: boolean;
  onClose: () => void;
  onPublish: (title: string, effectiveFrom: string) => void;
}) {
  const [title, setTitle] = useState(document?.title ?? "");
  const [from, setFrom] = useState(() => new Date().toLocaleDateString("en-CA"));

  // The first timetable of a running term normally applies from the first day of that term.
  useEffect(() => {
    if (!open || !first) return;
    api<Term[]>("/api/terms")
      .then((terms) => {
        const current = terms.find((t) => t.is_current);
        if (current) setFrom(current.start_date);
      })
      .catch(() => null);
  }, [open, first]);

  const gaps = document?.validation?.curriculum_gaps ?? [];
  return (
    <Modal open={open} onClose={onClose} title="Publish this timetable">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onPublish(title, from);
        }}
        className="space-y-4"
      >
        <p className="text-sm text-slate-700">
          {first
            ? "Faculty and students see it as soon as you publish."
            : `It replaces the current timetable of ${document?.sections_scheduled} section(s). Earlier versions stay in the history and can be restored.`}
        </p>
        <Field label="Title">
          {(id) => <input id={id} required maxLength={200} className={controlClass} value={title} onChange={(e) => setTitle(e.target.value)} />}
        </Field>
        <Field label="Classes count from" hint="Room history starts counting on this date.">
          {(id) => <input id={id} type="date" required className={controlClass} value={from} onChange={(e) => setFrom(e.target.value)} />}
        </Field>
        {gaps.length > 0 && (
          <Notice tone="warning">Some courses do not have all their weekly periods: {gaps.slice(0, 3).join("; ")}.</Notice>
        )}
        <div className="flex justify-end gap-2">
          <Btn onClick={onClose}>Cancel</Btn>
          <Btn type="submit" tone="publish" icon={Send} busy={busy}>Publish</Btn>
        </div>
      </form>
    </Modal>
  );
}

function HistoryList({ onOpenDraft, onChanged, onDeleted }: {
  onOpenDraft: (document: TimetableDocument) => void;
  onChanged: (text: string) => void;
  onDeleted: (id: number) => void;
}) {
  const [drafts, setDrafts] = useState<DraftSummary[] | null>(null);
  const [versions, setVersions] = useState<PublishedTimetable[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([
      api<DraftSummary[]>("/api/timetable/drafts"),
      api<PublishedTimetable[]>("/api/timetable/published"),
    ])
      .then(([d, v]) => {
        setDrafts(d);
        setVersions(v);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    }
    setBusy(false);
  }

  if (error && !drafts) return <Notice tone="error">{error}</Notice>;
  if (!drafts) return <p className="text-sm text-slate-600">Loading…</p>;
  return (
    <div className="-mx-5 -my-5 space-y-2 pb-2">
      {error && <div className="p-4"><Notice tone="error">{error}</Notice></div>}
      <h3 className="px-5 pt-4 text-sm font-semibold text-slate-900">Drafts</h3>
      {drafts.length === 0 ? (
        <p className="px-5 text-sm text-slate-600">No drafts. Every generated timetable is saved here until you publish or delete it.</p>
      ) : (
        <DataTable head={["Title", "Saved", "Penalty", ""]}>
          {drafts.map((d) => (
            <tr key={d.id}>
              <Td><span className="font-medium">{d.title}</span><span className="block text-xs text-slate-600">{d.sections} sections, {d.algorithm_name}</span></Td>
              <Td>{friendlyDate(d.updated_at)}</Td>
              <Td>{d.soft_penalty ?? "–"}</Td>
              <Td className="whitespace-nowrap text-right">
                <Btn disabled={busy} onClick={() => void run(async () => onOpenDraft(await api(`/api/timetable/drafts/${d.id}`)))}>Open</Btn>
                <button
                  type="button"
                  disabled={busy}
                  aria-label={`Delete draft ${d.title}`}
                  className="ml-1 rounded-md p-2 text-slate-600 hover:bg-rose-50 hover:text-rose-800"
                  onClick={() => void run(async () => {
                    await api(`/api/timetable/drafts/${d.id}`, { method: "DELETE" });
                    setDrafts(drafts.filter((x) => x.id !== d.id));
                    onDeleted(d.id);
                  })}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </Td>
            </tr>
          ))}
        </DataTable>
      )}
      <h3 className="px-5 pt-4 text-sm font-semibold text-slate-900">Published versions</h3>
      {versions.length === 0 ? (
        <p className="px-5 pb-4 text-sm text-slate-600">Nothing has been published yet.</p>
      ) : (
        <DataTable head={["Title", "In force", "Status", ""]}>
          {versions.map((v) => (
            <tr key={v.id}>
              <Td><span className="font-medium">{v.title}</span><span className="block text-xs text-slate-600">Version {v.version}, {v.sections_scheduled} section(s)</span></Td>
              <Td className="whitespace-nowrap">
                {friendlyDate(v.effective_from ?? v.created_at)}
                {v.effective_to && v.effective_from && v.effective_to >= v.effective_from && ` to ${friendlyDate(v.effective_to)}`}
              </Td>
              <Td>{v.is_active ? "In force" : "Replaced"}</Td>
              <Td className="text-right">
                {!v.is_active && (
                  <Btn
                    disabled={busy}
                    onClick={() => void run(async () => {
                      await api(`/api/timetable/published/${v.id}/restore`, { method: "POST" });
                      onChanged(`"${v.title}" version ${v.version} is in force again.`);
                    })}
                  >
                    Restore
                  </Btn>
                )}
              </Td>
            </tr>
          ))}
        </DataTable>
      )}
    </div>
  );
}
