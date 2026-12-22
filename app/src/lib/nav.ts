const FLAG = "vazhi.in-app";

/**
 * Move to another student page after the student already tapped to go on (Start, Continue, Next).
 * The next page's GET /api/sessions/me answers "welcome back"; the flag tells SessionGate that this
 * is the same visit, so it continues without asking again (FR-06 asks only on a real return).
 */
export function goTo(path: string): void {
  try {
    sessionStorage.setItem(FLAG, "1");
  } catch {
    // storage blocked: the next page shows Welcome back once, which still works
  }
  window.location.assign(path);
}

/** True once per goTo: reading it clears it, so a reload later asks again. */
export function takeInAppFlag(): boolean {
  try {
    const on = sessionStorage.getItem(FLAG) === "1";
    sessionStorage.removeItem(FLAG);
    return on;
  } catch {
    return false;
  }
}
