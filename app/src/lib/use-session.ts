"use client";
import { useEffect, useState } from "react";
import { getSession } from "@/lib/distress-api";
import { ApiError, type SessionView } from "@/lib/paused";

export type SessionLoad = { status: "loading" } | { status: "ready"; view: SessionView } | { status: "gone" } | { status: "error" };

/** Loads GET /api/sessions/me once. 401/410 = no live session on this device. */
export function useSession(): SessionLoad {
  const [s, setS] = useState<SessionLoad>({ status: "loading" });
  useEffect(() => {
    let live = true;
    getSession().then(
      (view) => live && setS({ status: "ready", view }),
      (e) => live && setS(e instanceof ApiError && (e.status === 401 || e.status === 410) ? { status: "gone" } : { status: "error" }),
    );
    return () => { live = false; };
  }, []);
  return s;
}
