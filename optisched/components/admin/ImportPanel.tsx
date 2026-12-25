"use client";

import { FileSpreadsheet, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { Btn, controlClass, DataTable, Field, Notice, Panel, Td } from "@/components/ui/kit";
import { api, downloadFile } from "@/lib/api";
import { cn } from "@/lib/utils";

type SheetResult = {
  key: string; title: string; source: string; rows: number; created: number; updated: number; unchanged: number;
  error_count: number; errors: { row: number; errors: string[]; data: Record<string, string> }[];
};
type ImportResult = {
  can_import: boolean; error_count: number; created: number; updated: number; ignored_sheets: string[];
  committed: boolean; sheets: SheetResult[];
};

export function ImportPanel({ isEmpty, onImported }: { isEmpty: boolean; onImported: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState<"check" | "save" | "demo" | "clear" | null>(null);
  const [message, setMessage] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [confirm, setConfirm] = useState("");

  async function send(list: File[], commit: boolean) {
    setBusy(commit ? "save" : "check");
    setMessage(null);
    const form = new FormData();
    list.forEach((f) => form.append("files", f));
    try {
      const result = await api<ImportResult>(`/api/import/workbook?commit=${commit}`, { method: "POST", body: form });
      if (result.committed) {
        setPreview(null);
        setFiles([]);
        setMessage({ tone: "success", text: `Import complete: ${result.created} added, ${result.updated} updated.` });
        onImported();
      } else {
        setPreview(result);
      }
    } catch (e) {
      setPreview(null);
      setMessage({ tone: "error", text: e instanceof Error ? e.message : "The import failed." });
    }
    setBusy(null);
  }

  function choose(list: FileList | null) {
    const next = [...(list ?? [])];
    if (next.length === 0) return;
    setFiles(next);
    void send(next, false);
  }

  async function act(kind: "demo" | "clear") {
    setBusy(kind);
    setMessage(null);
    try {
      const result = await api<{ message: string }>(
        kind === "demo" ? "/api/academic-data/load-demo-data" : "/api/academic-data/clear",
        { method: "POST", body: kind === "clear" ? { confirm } : undefined },
      );
      setMessage({ tone: "success", text: result.message });
      setConfirm("");
      onImported();
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof Error ? e.message : "This did not work." });
    }
    setBusy(null);
  }

  const problems = preview?.sheets.filter((s) => s.error_count > 0) ?? [];
  return (
    <div className="space-y-5">
      {message && <Notice tone={message.tone} onClose={() => setMessage(null)}>{message.text}</Notice>}
      <Panel
        title="Import from Excel or CSV"
        description="Use the files you already have. Sheets and columns are recognised by their names, and nothing is saved until you confirm the preview."
        actions={
          <Btn icon={FileSpreadsheet} onClick={() => void downloadFile("/api/import/template.xlsx", "template.xlsx").catch((e: Error) => setMessage({ tone: "error", text: e.message }))}>
            Download template
          </Btn>
        }
      >
        <div className="p-5">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              choose(e.dataTransfer.files);
            }}
            className={cn("rounded-lg border-2 border-dashed px-6 py-10 text-center", dragging ? "border-slate-900 bg-slate-50" : "border-slate-300")}
          >
            <p className="text-sm text-slate-700">Drop one workbook, or several .xlsx and .csv files, here</p>
            <Btn tone="primary" icon={Upload} className="mt-3" busy={busy === "check"} onClick={() => input.current?.click()}>
              {busy === "check" ? "Checking" : "Choose files"}
            </Btn>
            <input
              ref={input}
              type="file"
              multiple
              accept=".xlsx,.xlsm,.csv,.tsv"
              className="sr-only"
              aria-label="Files to import"
              tabIndex={-1}
              onChange={(e) => {
                choose(e.target.files);
                e.target.value = "";
              }}
            />
          </div>
        </div>
      </Panel>

      {preview && (
        <Panel
          title="Preview"
          description={files.map((f) => f.name).join(", ")}
          actions={
            <>
              <Btn onClick={() => setPreview(null)}>Cancel</Btn>
              <Btn tone="primary" busy={busy === "save"} disabled={!preview.can_import} onClick={() => void send(files, true)}>
                Import {preview.created + preview.updated} records
              </Btn>
            </>
          }
        >
          <DataTable head={["Data", "Found in", "Rows", "New", "Changed", "Already there", "Problems"]}>
            {preview.sheets.map((s, i) => (
              <tr key={i}>
                <Td className="font-medium">{s.title}</Td>
                <Td>{s.source}</Td>
                <Td>{s.rows}</Td>
                <Td>{s.created}</Td>
                <Td>{s.updated}</Td>
                <Td>{s.unchanged}</Td>
                <Td className={s.error_count ? "font-semibold text-rose-800" : ""}>{s.error_count}</Td>
              </tr>
            ))}
          </DataTable>
          <div className="space-y-3 border-t border-slate-200 p-5">
            {preview.error_count === 0 && !preview.can_import && <Notice>Everything in these files is already in OptiSched.</Notice>}
            {preview.can_import && <Notice tone="success">No problems found. Check the numbers, then import.</Notice>}
            {preview.ignored_sheets.length > 0 && <Notice tone="warning">Not recognised and skipped: {preview.ignored_sheets.join(", ")}.</Notice>}
            {problems.length > 0 && (
              <Notice tone="error">Correct {preview.error_count} row(s) in your file and choose it again. Nothing has been saved.</Notice>
            )}
            {problems.map((s) => (
              <div key={s.key + s.source}>
                <h3 className="text-sm font-semibold text-slate-900">{s.source}</h3>
                <ul className="mt-1.5 max-h-72 space-y-1 overflow-y-auto text-sm text-slate-700">
                  {s.errors.map((e) => (
                    <li key={e.row}>
                      <span className="font-medium text-slate-900 tabular-nums">Row {e.row}:</span> {e.errors.join(". ")}.
                    </li>
                  ))}
                  {s.error_count > s.errors.length && <li>and {s.error_count - s.errors.length} more rows.</li>}
                </ul>
              </div>
            ))}
          </div>
        </Panel>
      )}

      {isEmpty ? (
        <Panel title="Just looking around?" description="Load a synthetic university with two campuses, joint classes and electives.">
          <div className="p-5"><Btn busy={busy === "demo"} onClick={() => void act("demo")}>Load demo university</Btn></div>
        </Panel>
      ) : (
        <Panel title="Start again" description="Removes all sections, subjects, faculty, rooms, requirements, timings and timetables. Accounts, rules and terms stay. This cannot be undone.">
          <div className="flex flex-wrap items-end gap-3 p-5">
            <Field label='Type "DELETE ALL" to confirm'>
              {(id) => <input id={id} className={controlClass} value={confirm} autoComplete="off" onChange={(e) => setConfirm(e.target.value)} />}
            </Field>
            <Btn tone="danger" disabled={confirm !== "DELETE ALL"} busy={busy === "clear"} onClick={() => void act("clear")}>Delete all academic data</Btn>
          </div>
        </Panel>
      )}
    </div>
  );
}
