"use client";
import { useState, type FormEvent } from "react";
import { a } from "@/lib/admin-strings";
import type { AdminApi, KbRow } from "./api";
import { errorText } from "./errors";

export function KbEdit({ api, row, onDone }: { api: AdminApi; row: KbRow; onDone: () => void }) {
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    let data: Record<string, unknown>;
    try {
      data = JSON.parse(String(f.get("data")));
    } catch {
      setError(a.edit.badJson);
      return;
    }
    try {
      const saved = await api.editRow(row.table, row.id, {
        data,
        release: row.release,
        ai_drafted: false,
        base_version: row.version,
        source_name: String(f.get("source_name")) || undefined,
        source_url: String(f.get("source_url")) || undefined,
      });
      setError("");
      setMsg(`${a.edit.saved} ${saved.version}`);
    } catch (err) {
      setMsg("");
      setError(errorText(err));
    }
  }
  return (
    <section aria-labelledby="ed-h">
      <h2 id="ed-h">{a.edit.heading}: {row.id}</h2>
      <p className="note">{a.edit.note}</p>
      <form onSubmit={save} className="admin-form">
        <label>{a.edit.data}<textarea name="data" rows={10} defaultValue={JSON.stringify(row.data, null, 2)} /></label>
        <label>{a.edit.sourceName}<input name="source_name" defaultValue={row.source_name ?? ""} /></label>
        <label>{a.edit.sourceUrl}<input name="source_url" type="url" defaultValue={row.source_url ?? ""} /></label>
        {error && <p role="alert" className="admin-error">{error}</p>}
        {msg && <p role="status">{msg}</p>}
        <div className="row">
          <button type="submit" className="btn">{a.edit.save}</button>
          <button type="button" className="btn ghost" onClick={onDone}>{a.edit.cancel}</button>
        </div>
      </form>
    </section>
  );
}
