"use client";
import { useEffect, useState } from "react";
import { a } from "@/lib/admin-strings";
import { createRealApi, type AdminApi, type AdminMe, type KbRow } from "./api";
import { Login } from "./Login";
import { KbList } from "./KbList";
import { KbEdit } from "./KbEdit";
import { ApproveQueue } from "./ApproveQueue";

type View = { name: "list" } | { name: "queue" } | { name: "edit"; row: KbRow };

/** The whole admin UI. Mounted only from /admin, so student pages never load it. */
export function AdminApp({ api }: { api?: AdminApi }) {
  const [client] = useState<AdminApi>(() => api ?? createRealApi());
  const [me, setMe] = useState<AdminMe | null>(null);
  const [ready, setReady] = useState(false);
  const [view, setView] = useState<View>({ name: "list" });

  useEffect(() => {
    client.me().then(setMe, () => setMe(null)).finally(() => setReady(true));
  }, [client]);

  if (!ready) return <main id="main" className="wrap" />;
  if (!me) return <Login api={client} onLogin={setMe} />;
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
