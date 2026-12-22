"use client";
import { useEffect, useState } from "react";
import { a } from "@/lib/admin-strings";
import type { AdminApi, AdminMe, KbRow } from "./api";
import { errorText } from "./errors";
import { KB_TABLES } from "./KbList";

const show = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v));

export function ApproveQueue({ api, me }: { api: AdminApi; me: AdminMe }) {
  const [table, setTable] = useState<KbRow["table"]>("careers");
  const [drafts, setDrafts] = useState<KbRow[] | null>(null);
  const [sel, setSel] = useState<{ draft: KbRow; live: KbRow | undefined } | null>(null);
  const [opened, setOpened] = useState(false);
  const [noSource, setNoSource] = useState(false);
  const [cleared, setCleared] = useState<string[]>([]);
  const [checkedOn, setCheckedOn] = useState(() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; });
  const [reason, setReason] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const canDecide = me.roles.includes("fact_checker");

  const reload = () => api.listKb(table, { status: "draft" }).then(setDrafts, (e) => setError(errorText(e)));
  useEffect(() => { setSel(null); setDrafts(null); reload(); }, [api, table]); // eslint-disable-line react-hooks/exhaustive-deps

  async function open(d: KbRow) {
    let versions: KbRow[];
    try { versions = await api.getRow(d.table, d.id); } catch (e) { setMsg(""); setError(errorText(e)); return; }
    setSel({ draft: d, live: versions.find((v) => v.status === "approved") });
    setOpened(false); setNoSource(false); setCleared([]); setReason(null); setMsg(""); setError("");
  }
  const warnings = sel?.draft.validation?.blocking_warnings ?? [];
  const codes = [...new Set(warnings.map((w) => w.code))];
  const hasErrors = (sel?.draft.validation?.errors.length ?? 0) > 0;
  const ready = (opened || (!sel?.draft.source_url && noSource)) && !hasErrors && codes.every((c) => cleared.includes(c));

  async function decide(fn: () => Promise<unknown>, done: string) {
    try { await fn(); setMsg(done); setError(""); setSel(null); reload(); } catch (e) { setMsg(""); setError(errorText(e)); }
  }
  const approve = () => sel && decide(() => api.approve(sel.draft.table, sel.draft.id, sel.draft.version, { source_url_opened: true, checked_on: checkedOn, cleared_warnings: cleared as ("INSTRUCTION_LIKE_TEXT" | "OFF_SOURCE_URL")[] }), a.queue.approved);
  const reject = () => {
    if (!sel || (reason ?? "").trim().length < 3) { setError(a.queue.reasonNeeded); return; }
    return decide(() => api.reject(sel.draft.table, sel.draft.id, sel.draft.version, reason!.trim()), a.queue.rejected);
  };

  const fields = sel ? [...new Set([...Object.keys(sel.draft.data), ...Object.keys(sel.live?.data ?? {})])] : [];
  return (
    <section aria-labelledby="q-h">
      <h2 id="q-h">{a.queue.heading}</h2>
      <p className="note">{a.queue.lead}</p>
      <label>{a.list.table}
        <select value={table} onChange={(e) => setTable(e.target.value as KbRow["table"])}>{KB_TABLES.map((t) => <option key={t}>{t}</option>)}</select>
      </label>
      {msg && <p role="status">{msg}</p>}
      {error && <p role="alert" className="admin-error">{error}</p>}
      {drafts?.length === 0 && <p>{a.queue.empty}</p>}
      <ul className="plist">
        {drafts?.map((d) => (
          <li key={`${d.id}-${d.version}`}>
            <button type="button" className="btn ghost" onClick={() => open(d)}>{d.id} · v{d.version}</button>
          </li>
        ))}
      </ul>
      {!sel && drafts && drafts.length > 0 && <p>{a.queue.pick}</p>}
      {sel && (
        <div>
          <table className="tbl" aria-label={a.queue.diffLabel}>
            <thead><tr><th scope="col" /><th scope="col">{a.queue.live}</th><th scope="col">{a.queue.draft}</th></tr></thead>
            <tbody>
              {fields.map((f) => {
                const l = sel.live?.data[f], d = sel.draft.data[f], changed = show(l) !== show(d);
                return <tr key={f}><th scope="row">{f}{changed && <span className="label"> · {a.queue.changed}</span>}</th><td>{l === undefined ? "" : show(l)}</td><td><b>{d === undefined ? "" : show(d)}</b></td></tr>;
              })}
            </tbody>
          </table>
          {!sel.live && <p className="note">{a.queue.noLive}</p>}
          {(sel.draft.validation?.errors.length ?? 0) > 0 && (<><h3>{a.queue.errors}</h3><ul>{sel.draft.validation!.errors.map((e) => <li key={e}>{e}</li>)}</ul></>)}
          {codes.length > 0 && (
            <fieldset><legend>{a.queue.warnings}</legend>
              {codes.map((c) => (
                <label key={c}><input type="checkbox" checked={cleared.includes(c)} onChange={(e) => setCleared(e.target.checked ? [...cleared, c] : cleared.filter((x) => x !== c))} /> {a.queue.warn[c]} ({warnings.filter((w) => w.code === c).map((w) => w.field).join(", ")}): {a.queue.clear}</label>
              ))}
            </fieldset>
          )}
          {sel.draft.source_url && <p><a href={sel.draft.source_url} target="_blank" rel="noopener noreferrer" onClick={() => setOpened(true)}>{a.queue.openSource}</a>{opened && <span className="label"> · {a.queue.sourceOpened}</span>}</p>}
          {canDecide && (
            <div className="row">
              <label>{a.queue.checkedOn}<input type="date" value={checkedOn} onChange={(e) => setCheckedOn(e.target.value)} /></label>
              <button type="button" className="btn" disabled={!ready} onClick={approve}>{a.queue.approve}</button>
              <button type="button" className="btn ghost" onClick={() => setReason("")}>{a.queue.reject}</button>
            </div>
          )}
          {sel.draft.source_url ? null : <p><label><input type="checkbox" checked={noSource} onChange={(e) => setNoSource(e.target.checked)} /> {a.queue.noWebSource}</label></p>}
          {canDecide && !opened && sel.draft.source_url && <p className="note">{a.queue.needSource}</p>}
          {reason !== null && (
            <div className="row">
              <label>{a.queue.reason}<input value={reason} onChange={(e) => setReason(e.target.value)} /></label>
              <button type="button" className="btn" onClick={reject}>{a.queue.sendReject}</button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
