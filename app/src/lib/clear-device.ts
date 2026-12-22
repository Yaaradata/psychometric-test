/** After DELETE /sessions/me: remove every trace of the session on this device (FR-05, C4). */
export async function clearDevice(): Promise<void> {
  try {
    localStorage.clear();
    sessionStorage.clear();
  } catch {
    /* storage blocked: nothing to clear */
  }
  if (typeof caches !== "undefined") {
    await Promise.all((await caches.keys()).map((k) => caches.delete(k)));
  }
  if (typeof indexedDB !== "undefined" && typeof indexedDB.databases === "function") {
    const dbs = await indexedDB.databases();
    await Promise.all(
      dbs.map(
        (d) =>
          new Promise<void>((resolve) => {
            if (!d.name) return resolve();
            const r = indexedDB.deleteDatabase(d.name);
            r.onsuccess = r.onerror = r.onblocked = () => resolve();
          }),
      ),
    );
  }
}
