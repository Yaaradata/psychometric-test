"use client";
import { useCallback, useState } from "react";
import { a } from "@/lib/admin-strings";
import type { AdminApi } from "./api";
import { errorText } from "./errors";
import { usePaged } from "./usePaged";

export function Flagged({ api }: { api: AdminApi }) {
  const f = useCallback((c?: string) => api.listFlagged(c), [api]);
  const { items, setItems, error, setError, hasMore, more } = usePaged(f);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");

  async function review(id: string) {
    try {
      await api.markReviewed(id, notes[id]?.trim() || undefined);
      setItems((l) => l && l.map((x) => (x.flag_id === id ? { ...x, reviewed: true } : x)));
      setMsg(a.flagged.done); setError("");
    } catch (e) { setMsg(""); setError(errorText(e)); }
  }
  return (
    <section aria-labelledby="fl-h">
      <h2 id="fl-h">{a.flagged.heading}</h2>
      <p className="note">{a.flagged.lead}</p>
      {msg && <p role="status">{msg}</p>}
      {error && <p role="alert" className="admin-error">{error}</p>}
      {items === null && !error && <p>{a.common.loading}</p>}
      {items?.length === 0 && <p>{a.common.empty}</p>}
      {items && items.length > 0 && (
        <table className="tbl" aria-label={a.flagged.heading}>
          <thead><tr>{(["date", "level", "source", "excerpt", "outcome", "status", "action"] as const).map((c) => <th key={c} scope="col">{a.flagged.cols[c]}</th>)}</tr></thead>
          <tbody>
            {items.map((x) => (
              <tr key={x.flag_id}>
                <td>{x.created_on}</td>
                <td>{a.flagged.level[x.level]}</td>
                <td>{a.flagged.source[x.source]}</td>
                <td>{x.masked_excerpt}</td>
                <td>{x.outcome ? a.flagged.outcome[x.outcome] : ""}</td>
                <td>{x.reviewed ? a.flagged.reviewed : a.flagged.pending}</td>
                <td>
                  {!x.reviewed && (
                    <>
                      <label>{a.flagged.note}
                        <input value={notes[x.flag_id] ?? ""} maxLength={500} onChange={(e) => setNotes({ ...notes, [x.flag_id]: e.target.value })} />
                      </label>
                      <button type="button" className="btn ghost" onClick={() => review(x.flag_id)}>{a.flagged.markReviewed}</button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {hasMore && <button type="button" className="btn ghost" onClick={more}>{a.common.loadMore}</button>}
    </section>
  );
}
