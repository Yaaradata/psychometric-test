import { useCallback, useEffect, useState } from "react";
import type { Page } from "./api";
import { errorText } from "./errors";

/** Cursor-paged list: loads the first page, `more()` appends the next. */
export function usePaged<T>(fetchPage: (cursor?: string) => Promise<Page<T>>) {
  const [items, setItems] = useState<T[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState("");
  const load = useCallback((c?: string) => fetchPage(c).then(
    (p) => { setItems((prev) => (c ? [...(prev ?? []), ...p.items] : p.items)); setCursor(p.next_cursor); setError(""); },
    (e) => setError(errorText(e)),
  ), [fetchPage]);
  useEffect(() => { setItems(null); load(); }, [load]);
  return { items, setItems, error, setError, hasMore: cursor !== null, more: () => cursor && load(cursor) };
}
