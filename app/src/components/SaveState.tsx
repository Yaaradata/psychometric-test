"use client";
import { useEffect, useState } from "react";
import type { AnswerQueue, SaveState as State } from "@/lib/answer-queue";
import { strings } from "@/lib/strings";

/** Small "Saved" / "Will save when you're back online" indicator; offline banner as in prototype draft 5. */
export function SaveState({ queue }: { queue: AnswerQueue }) {
  const t = strings.offline;
  const [state, setState] = useState<State>("saved");
  const [online, setOnline] = useState(true);

  useEffect(() => {
    setOnline(navigator.onLine);
    const up = () => {
      setOnline(true);
      void queue.flush();
    };
    const down = () => setOnline(false);
    window.addEventListener("online", up);
    window.addEventListener("offline", down);
    void queue.state().then(setState);
    const un = queue.subscribe(setState);
    if (navigator.onLine) void queue.flush(); // a reload with pending answers replays them
    return () => {
      window.removeEventListener("online", up);
      window.removeEventListener("offline", down);
      un();
    };
  }, [queue]);

  return (
    <>
      {!online && (
        <div id="off" role="status" className="offline-banner">
          {t.banner}
        </div>
      )}
      <span className="save-state" role="status" aria-live="polite">
        {state === "saved" ? t.saved : t.pending}
      </span>
    </>
  );
}
