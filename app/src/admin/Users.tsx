"use client";
import { useEffect, useState } from "react";
import { a } from "@/lib/admin-strings";
import type { AdminApi, AdminMe, AdminRole, AdminUser, CreatedUser } from "./api";
import { errorText } from "./errors";

const ROLES: AdminRole[] = ["editor", "fact_checker", "safety_reviewer", "admin"];
const USERNAME = /^[a-z][a-z0-9_.-]{2,31}$/;

function RolePicker({ value, onChange }: { value: AdminRole[]; onChange: (r: AdminRole[]) => void }) {
  return (
    <>
      {ROLES.map((r) => (
        <label key={r}>
          <input type="checkbox" checked={value.includes(r)} onChange={(e) => onChange(e.target.checked ? [...value, r] : value.filter((x) => x !== r))} /> {a.users.roleNames[r]}
        </label>
      ))}
    </>
  );
}

export function Users({ api, me }: { api: AdminApi; me: AdminMe }) {
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [created, setCreated] = useState<CreatedUser | null>(null);
  const [form, setForm] = useState({ username: "", display_name: "", roles: [] as AdminRole[] });
  const [editing, setEditing] = useState<{ username: string; roles: AdminRole[]; password: string } | null>(null);

  const reload = () => api.listUsers().then(setUsers, (e) => setError(errorText(e)));
  useEffect(() => { reload(); }, [api]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run(fn: () => Promise<void>, done: string) {
    try { await fn(); setMsg(done); setError(""); await reload(); } catch (e) { setMsg(""); setError(errorText(e)); }
  }
  const create = (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!USERNAME.test(form.username)) { setMsg(""); setError(a.users.badUsername); return; }
    if (form.roles.length === 0) { setMsg(""); setError(a.users.needRole); return; }
    return run(async () => { setCreated(await api.createUser(form)); setForm({ username: "", display_name: "", roles: [] }); }, a.users.created);
  };
  const saveRoles = () => editing && run(async () => {
    await api.updateUser(editing.username, { roles: editing.roles, current_password: editing.password });
    setEditing(null);
  }, a.users.updated);

  return (
    <section aria-labelledby="us-h">
      <h2 id="us-h">{a.users.heading}</h2>
      <p className="note">{a.users.lead}</p>
      {msg && <p role="status">{msg}</p>}
      {error && <p role="alert" className="admin-error">{error}</p>}
      {created && (
        <div className="note">
          <p><b>{a.users.token}</b>: <code>{created.setup_token}</code></p>
          <p>{a.users.expires}: {created.setup_expires_at}</p>
          <button type="button" className="btn ghost" onClick={() => setCreated(null)}>{a.common.done}</button>
        </div>
      )}
      {users === null && !error && <p>{a.common.loading}</p>}
      {users && (
        <table className="tbl" aria-label={a.users.heading}>
          <thead><tr>{(["username", "name", "roles", "status", "lastLogin", "actions"] as const).map((c) => <th key={c} scope="col">{a.users.cols[c]}</th>)}</tr></thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.username}>
                <td>{u.username}</td><td>{u.display_name}</td>
                <td>{u.roles.map((r) => a.users.roleNames[r]).join(", ")}</td>
                <td>{u.disabled ? a.users.disabled : a.users.active}</td>
                <td>{u.last_login_at ?? a.common.never}</td>
                <td>
                  <button type="button" className="btn ghost" onClick={() => setEditing({ username: u.username, roles: u.roles, password: "" })}>{a.users.changeRoles}</button>
                  {u.username !== me.username && (
                    <button type="button" className="btn ghost" onClick={() => run(async () => { await api.updateUser(u.username, { disabled: !u.disabled }); }, a.users.updated)}>
                      {u.disabled ? a.users.enable : a.users.disable}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {editing && (
        <fieldset>
          <legend>{a.users.changeRoles}: {editing.username}</legend>
          <RolePicker value={editing.roles} onChange={(roles) => setEditing({ ...editing, roles })} />
          <label>{a.users.password}
            <input type="password" autoComplete="current-password" value={editing.password} onChange={(e) => setEditing({ ...editing, password: e.target.value })} />
          </label>
          <button type="button" className="btn" onClick={saveRoles}>{a.users.saveRoles}</button>
        </fieldset>
      )}
      {users && users.length >= 5 ? <p className="note">{a.users.max}</p> : (
        <form onSubmit={create}>
          <h3>{a.users.create}</h3>
          <label>{a.users.username}
            <input value={form.username} autoComplete="off" onChange={(e) => setForm({ ...form, username: e.target.value })} />
          </label>
          <label>{a.users.displayName}
            <input value={form.display_name} maxLength={64} onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
          </label>
          <fieldset><legend>{a.users.roles}</legend><RolePicker value={form.roles} onChange={(roles) => setForm({ ...form, roles })} /></fieldset>
          <button type="submit" className="btn">{a.users.submit}</button>
        </form>
      )}
    </section>
  );
}
