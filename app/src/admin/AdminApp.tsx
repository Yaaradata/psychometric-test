"use client";
import { useEffect, useState } from "react";
import { a } from "@/lib/admin-strings";
import { ApiError, createRealApi, type AdminApi, type AdminMe, type KbRow } from "./api";
import { Login } from "./Login";
import { KbList } from "./KbList";
import { KbEdit } from "./KbEdit";
import { ApproveQueue } from "./ApproveQueue";
import { Flagged } from "./Flagged";
import { Users } from "./Users";
import { AuditLog } from "./AuditLog";
import { Settings } from "./Settings";
import { MetricsView } from "./MetricsView";

type View = { name: "list" } | { name: "queue" } | { name: "flagged" } | { name: "users" } | { name: "audit" } | { name: "settings" } | { name: "metrics" } | { name: "edit"; row: KbRow };

type Call = (...args: unknown[]) => Promise<unknown>;

/** Any 401 from a screen call (session ended) sends the user back to login with a plain message. */
function withSessionGuard(inner: AdminApi, onExpired: () => void): AdminApi {
  const guard = <A extends unknown[], R>(fn: (...args: A) => Promise<R>) => async (...args: A): Promise<R> => {
    try { return await fn(...args); } catch (e) { if (e instanceof ApiError && e.status === 401) onExpired(); throw e; }
  };
  const { login, logout, me, ...screens } = inner;
  const guarded = Object.fromEntries(Object.entries(screens).map(([k, fn]) => [k, guard(fn as Call)])) as typeof screens;
  return { login, logout, me, ...guarded };
}

/** The whole admin UI. Mounted only from /admin, so student pages never load it. */
export function AdminApp({ api }: { api?: AdminApi }) {
  const [expired, setExpired] = useState(false);
  const [client] = useState<AdminApi>(() => withSessionGuard(api ?? createRealApi(), () => { setExpired(true); setMe(null); }));
  const [me, setMe] = useState<AdminMe | null>(null);
  const [ready, setReady] = useState(false);
  const [view, setView] = useState<View>({ name: "list" });

  useEffect(() => {
    client.me().then(setMe, () => setMe(null)).finally(() => setReady(true));
  }, [client]);

  if (!ready) return <main id="main" className="wrap" />;
  if (!me) return <Login api={client} onLogin={(m) => { setExpired(false); setMe(m); }} notice={expired ? a.errors.session : undefined} />;
  const can = (...roles: string[]) => roles.some((r) => me.roles.includes(r as AdminMe["roles"][number]));
  const tabs: { name: Exclude<View, { name: "edit" }>["name"]; label: string; show: boolean }[] = [
    { name: "list", label: a.nav.list, show: can("editor", "fact_checker", "admin") },
    { name: "queue", label: a.nav.queue, show: true },
    { name: "flagged", label: a.nav.flagged, show: can("safety_reviewer", "admin") },
    { name: "audit", label: a.nav.audit, show: can("fact_checker", "admin") },
    { name: "users", label: a.nav.users, show: can("admin") },
    { name: "settings", label: a.nav.settings, show: can("admin") },
    { name: "metrics", label: a.nav.metrics, show: true },
  ];
  const logout = async () => { await client.logout(); setMe(null); };
  return (
    <main id="main" className="wrap admin">
      <header className="admin-bar">
        <h1 className="headline">{a.title}</h1>
        <nav aria-label={a.nav.label} className="tabs">
          {tabs.filter((t) => t.show).map((t) => (
            <button key={t.name} type="button" className="btn ghost" aria-pressed={view.name === t.name} onClick={() => setView({ name: t.name } as View)}>{t.label}</button>
          ))}
          <button type="button" className="btn ghost" onClick={logout}>{a.nav.logout}</button>
        </nav>
      </header>
      {view.name === "list" && <KbList api={client} onEdit={(row) => setView({ name: "edit", row })} />}
      {view.name === "queue" && <ApproveQueue api={client} me={me} />}
      {view.name === "flagged" && <Flagged api={client} />}
      {view.name === "users" && <Users api={client} me={me} />}
      {view.name === "audit" && <AuditLog api={client} />}
      {view.name === "settings" && <Settings api={client} />}
      {view.name === "metrics" && <MetricsView api={client} />}
      {view.name === "edit" && <KbEdit api={client} row={view.row} onDone={() => setView({ name: "list" })} />}
    </main>
  );
}
