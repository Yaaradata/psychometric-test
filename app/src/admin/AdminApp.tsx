"use client";
import { useEffect, useState } from "react";
import { a } from "@/lib/admin-strings";
import { ApiError, createRealApi, type AdminApi, type AdminMe, type KbRow } from "./api";
import { Login } from "./Login";
import { KbList } from "./KbList";
import { KbEdit } from "./KbEdit";
import { ApproveQueue } from "./ApproveQueue";

type View = { name: "list" } | { name: "queue" } | { name: "edit"; row: KbRow };

/** Any 401 from a screen call (session ended) sends the user back to login with a plain message. */
function withSessionGuard(inner: AdminApi, onExpired: () => void): AdminApi {
  const guard = <A extends unknown[], R>(fn: (...args: A) => Promise<R>) => async (...args: A): Promise<R> => {
    try { return await fn(...args); } catch (e) { if (e instanceof ApiError && e.status === 401) onExpired(); throw e; }
  };
  return { ...inner, listKb: guard(inner.listKb), getRow: guard(inner.getRow), editRow: guard(inner.editRow), approve: guard(inner.approve), reject: guard(inner.reject) };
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
  const logout = async () => { await client.logout(); setMe(null); };
  return (
    <main id="main" className="wrap admin">
      <header className="admin-bar">
        <h1 className="headline">{a.title}</h1>
        <nav aria-label={a.nav.label} className="tabs">
          <button type="button" className="btn ghost" aria-pressed={view.name === "list"} onClick={() => setView({ name: "list" })}>{a.nav.list}</button>
          <button type="button" className="btn ghost" aria-pressed={view.name === "queue"} onClick={() => setView({ name: "queue" })}>{a.nav.queue}</button>
          <button type="button" className="btn ghost" onClick={logout}>{a.nav.logout}</button>
        </nav>
      </header>
      {view.name === "list" && <KbList api={client} onEdit={(row) => setView({ name: "edit", row })} />}
      {view.name === "queue" && <ApproveQueue api={client} me={me} />}
      {view.name === "edit" && <KbEdit api={client} row={view.row} onDone={() => setView({ name: "list" })} />}
    </main>
  );
}
