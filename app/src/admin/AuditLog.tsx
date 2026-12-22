"use client";
import { useCallback } from "react";
import { a } from "@/lib/admin-strings";
import type { AdminApi } from "./api";
import { usePaged } from "./usePaged";

export function AuditLog({ api }: { api: AdminApi }) {
  const f = useCallback((c?: string) => api.listAudit(c), [api]);
  const { items, error, hasMore, more } = usePaged(f);
  return (
    <section aria-labelledby="au-h">
      <h2 id="au-h">{a.audit.heading}</h2>
      <p className="note">{a.audit.lead}</p>
      {error && <p role="alert" className="admin-error">{error}</p>}
      {items === null && !error && <p>{a.common.loading}</p>}
      {items?.length === 0 && <p>{a.common.empty}</p>}
      {items && items.length > 0 && (
        <table className="tbl" aria-label={a.audit.heading}>
          <thead><tr>{(["at", "actor", "action", "target", "detail"] as const).map((c) => <th key={c} scope="col">{a.audit.cols[c]}</th>)}</tr></thead>
          <tbody>
            {items.map((x, i) => (
              <tr key={`${x.at}-${i}`}>
                <td>{x.at}</td><td>{x.actor}</td><td>{a.audit.actions[x.action]}</td><td>{x.target}</td>
                <td>{x.detail ? JSON.stringify(x.detail) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {hasMore && <button type="button" className="btn ghost" onClick={more}>{a.common.loadMore}</button>}
    </section>
  );
}
