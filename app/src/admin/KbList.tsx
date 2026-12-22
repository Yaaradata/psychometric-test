"use client";
import { useEffect, useState } from "react";
import { a } from "@/lib/admin-strings";
import type { AdminApi, KbRow, KbStatus, KbTableName } from "./api";
import { errorText } from "./errors";

export const KB_TABLES: KbTableName[] = ["careers", "career_aliases", "courses", "entrance_exams", "pathway_steps", "skills", "deep_dive_sets", "group_subjects", "degrees", "degree_subjects", "internship_types", "interest_items", "tie_breakers", "action_templates", "worry_lines", "talk_it_over_questions", "banned_phrases", "distress_terms", "report_template", "question_options", "distress_screen_text", "glossary"];
export const STATUSES: KbStatus[] = ["draft", "approved", "superseded", "rejected"];

export function KbList({ api, onEdit }: { api: AdminApi; onEdit: (row: KbRow) => void }) {
  const [table, setTable] = useState<KbTableName>("careers");
  const [status, setStatus] = useState<KbStatus | "">("");
  const [rows, setRows] = useState<KbRow[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    setRows(null);
    setError("");
    api.listKb(table, status ? { status } : undefined).then(
      (r) => live && setRows(r),
      (e) => live && setError(errorText(e)),
    );
    return () => { live = false; };
  }, [api, table, status]);

  return (
    <section aria-labelledby="kb-h">
      <h2 id="kb-h">{a.list.heading}</h2>
      <div className="row">
        <label>{a.list.table}
          <select value={table} onChange={(e) => setTable(e.target.value as KbTableName)}>
            {KB_TABLES.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </label>
        <label>{a.list.status}
          <select value={status} onChange={(e) => setStatus(e.target.value as KbStatus | "")}>
            <option value="">{a.list.all}</option>
            {STATUSES.map((s) => <option key={s} value={s}>{a.list.statuses[s]}</option>)}
          </select>
        </label>
      </div>
      {error && <p role="alert" className="admin-error">{error}</p>}
      {rows === null && !error && <p>{a.list.loading}</p>}
      {rows?.length === 0 && <p>{a.list.empty}</p>}
      {rows && rows.length > 0 && (
        <table className="tbl">
          <thead><tr>{Object.values(a.list.cols).map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.id}-${r.version}`}>
                <td data-label={a.list.cols.row}><b>{String(r.data.title ?? r.id)}</b><div className="label">{r.id}</div></td>
                <td data-label={a.list.cols.version}>{r.version}</td>
                <td data-label={a.list.cols.status}>{a.list.statuses[r.status]}</td>
                <td data-label={a.list.cols.source}>{r.source_url ?? ""}</td>
                <td data-label={a.list.cols.actions}>
                  {r.status !== "superseded" && <button type="button" className="btn ghost" onClick={() => onEdit(r)}>{a.list.edit}</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
