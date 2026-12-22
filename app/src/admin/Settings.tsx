"use client";
import { useEffect, useState } from "react";
import { a } from "@/lib/admin-strings";
import type { AdminApi, AppConfig } from "./api";
import { errorText } from "./errors";

type Dict = Record<string, unknown>;
const fmt = (v: unknown) => (typeof v === "boolean" ? (v ? a.settings.yes : a.settings.no) : Array.isArray(v) ? v.join(", ") : String(v));

function ReadOnly({ title, rows, labels }: { title: string; rows: Dict | undefined; labels: Record<string, string> }) {
  if (!rows) return null;
  return (
    <>
      <h3>{title}</h3>
      <dl>
        {Object.entries(rows).map(([k, v]) => <div key={k}><dt>{labels[k] ?? k}</dt><dd>{fmt(v)}</dd></div>)}
      </dl>
    </>
  );
}

export function Settings({ api }: { api: AdminApi }) {
  const [cfg, setCfg] = useState<AppConfig | null>(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => { api.getConfig().then(setCfg, (e) => setError(errorText(e))); }, [api]);

  async function save(ev: React.FormEvent) {
    ev.preventDefault();
    if (!cfg) return;
    try {
      // only the settable fields; security and hard limits are read-only
      setCfg(await api.updateConfig({ release: cfg.release, helpline_block_id: cfg.helpline_block_id }));
      setMsg(a.settings.saved); setError("");
    } catch (e) { setMsg(""); setError(errorText(e)); }
  }
  return (
    <section aria-labelledby="se-h">
      <h2 id="se-h">{a.settings.heading}</h2>
      <p className="note">{a.settings.lead}</p>
      {msg && <p role="status">{msg}</p>}
      {error && <p role="alert" className="admin-error">{error}</p>}
      {!cfg && !error && <p>{a.common.loading}</p>}
      {cfg && (
        <>
          <form onSubmit={save}>
            <label>{a.settings.release}
              <input value={cfg.release ?? ""} onChange={(e) => setCfg({ ...cfg, release: e.target.value as AppConfig["release"] })} />
            </label>
            <label>{a.settings.helpline}
              <input value={cfg.helpline_block_id ?? ""} onChange={(e) => setCfg({ ...cfg, helpline_block_id: e.target.value })} />
            </label>
            <button type="submit" className="btn">{a.settings.save}</button>
          </form>
          <ReadOnly title={a.settings.securityHeading} rows={cfg.security as Dict | undefined} labels={a.settings.security} />
          <ReadOnly title={a.settings.limitsHeading} rows={cfg.hard_limits as Dict | undefined} labels={a.settings.limits} />
        </>
      )}
    </section>
  );
}
