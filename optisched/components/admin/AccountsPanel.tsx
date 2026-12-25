"use client";

import { KeyRound, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Btn, controlClass, DataTable, Field, Modal, Notice, Panel, Td } from "@/components/ui/kit";
import { api } from "@/lib/api";
import { AUTH_MODE } from "@/lib/auth-mode";
import type { User } from "@/lib/types";

const ROLES = { admin: "Administrator", faculty: "Faculty", student: "Student" };

export function AccountsPanel({ currentEmail }: { currentEmail: string }) {
  const [users, setUsers] = useState<User[] | null>(null);
  const [message, setMessage] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const [dialog, setDialog] = useState<{ kind: "add" } | { kind: "password" | "delete"; user: User } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () => api<User[]>("/api/users").then(setUsers).catch((e: Error) => setMessage({ tone: "error", text: e.message })),
    [],
  );
  useEffect(() => {
    void load();
  }, [load]);

  async function run(action: () => Promise<unknown>, success: string) {
    setBusy(true);
    setError("");
    try {
      await action();
      setDialog(null);
      setMessage({ tone: "success", text: success });
      await load();
    } catch (e) {
      const text = e instanceof Error ? e.message : "This did not work.";
      if (dialog) setError(text);
      else setMessage({ tone: "error", text });
    }
    setBusy(false);
  }
  const close = () => {
    setDialog(null);
    setError("");
  };

  return (
    <div className="space-y-5">
      {message && <Notice tone={message.tone} onClose={() => setMessage(null)}>{message.text}</Notice>}
      <Panel
        title="Accounts"
        description={
          AUTH_MODE === "local"
            ? "People sign in with the email and password you set here."
            : "People sign in with Clerk. An account here with the same email decides their role."
        }
        actions={<Btn tone="primary" icon={Plus} onClick={() => setDialog({ kind: "add" })}>Add account</Btn>}
      >
        {!users ? <p className="p-8 text-center text-sm text-slate-600">Loading…</p> : (
          <DataTable head={["Name", "Email", "Role", "Status", <span key="a" className="sr-only">Actions</span>]}>
            {users.map((u) => {
              const self = u.email.toLowerCase() === currentEmail.toLowerCase();
              return (
                <tr key={u.id}>
                  <Td className="font-medium">{u.name || "–"}{self && <span className="font-normal text-slate-600"> (you)</span>}</Td>
                  <Td>{u.email}</Td>
                  <Td>
                    <select
                      aria-label={`Role of ${u.email}`}
                      disabled={self || busy}
                      className={`${controlClass} w-36`}
                      value={u.role}
                      onChange={(e) => void run(() => api(`/api/users/${u.id}`, { method: "PUT", body: { role: e.target.value } }), `${u.email} is now ${ROLES[e.target.value as User["role"]].toLowerCase()}.`)}
                    >
                      {Object.entries(ROLES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  </Td>
                  <Td>
                    <label className="flex h-9 items-center gap-2">
                      <input
                        type="checkbox"
                        className="h-4 w-4 accent-slate-900"
                        disabled={self || busy}
                        checked={u.is_active !== false}
                        onChange={(e) => void run(() => api(`/api/users/${u.id}`, { method: "PUT", body: { is_active: e.target.checked } }), e.target.checked ? `${u.email} can sign in again.` : `${u.email} can no longer sign in.`)}
                      />
                      Can sign in
                    </label>
                  </Td>
                  <Td className="whitespace-nowrap text-right">
                    <button type="button" aria-label={`Set a new password for ${u.email}`} title="Set a new password" className="rounded-md p-2 text-slate-600 hover:bg-slate-200/60" onClick={() => setDialog({ kind: "password", user: u })}><KeyRound className="h-4 w-4" /></button>
                    {!self && <button type="button" aria-label={`Delete ${u.email}`} title="Delete" className="rounded-md p-2 text-slate-600 hover:bg-rose-50 hover:text-rose-800" onClick={() => setDialog({ kind: "delete", user: u })}><Trash2 className="h-4 w-4" /></button>}
                  </Td>
                </tr>
              );
            })}
          </DataTable>
        )}
      </Panel>

      <Modal open={Boolean(dialog)} onClose={close} title={dialog?.kind === "add" ? "Add account" : dialog?.kind === "password" ? `New password for ${dialog.user.email}` : `Delete ${dialog?.user.email ?? ""}?`}>
        {error && <div className="mb-4"><Notice tone="error">{error}</Notice></div>}
        {dialog?.kind === "delete" ? (
          <>
            <p className="text-sm text-slate-700">They can no longer sign in. Timetables are not affected.</p>
            <div className="mt-5 flex justify-end gap-2">
              <Btn onClick={close}>Cancel</Btn>
              <Btn tone="danger" busy={busy} onClick={() => void run(() => api(`/api/users/${dialog.user.id}`, { method: "DELETE" }), `${dialog.user.email} deleted.`)}>Delete</Btn>
            </div>
          </>
        ) : (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              const body = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
              if (dialog?.kind === "password") void run(() => api(`/api/users/${dialog.user.id}`, { method: "PUT", body }), "Password changed.");
              else void run(() => api("/api/users", { method: "POST", body }), `${body.email} can now sign in.`);
            }}
          >
            {dialog?.kind === "add" && (
              <>
                <Field label="Name">{(id) => <input id={id} name="name" required className={controlClass} autoComplete="off" />}</Field>
                <Field label="Email" hint="For faculty, use the same email as in Academic data.">{(id) => <input id={id} name="email" type="email" required className={controlClass} autoComplete="off" />}</Field>
                <Field label="Role">{(id) => <select id={id} name="role" defaultValue="faculty" className={controlClass}>{Object.entries(ROLES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>}</Field>
              </>
            )}
            <Field label="Password" hint="At least 8 characters.">{(id) => <input id={id} name="password" type="password" required minLength={8} className={controlClass} autoComplete="new-password" />}</Field>
            <div className="flex justify-end gap-2">
              <Btn onClick={close}>Cancel</Btn>
              <Btn type="submit" tone="primary" busy={busy}>Save</Btn>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}
