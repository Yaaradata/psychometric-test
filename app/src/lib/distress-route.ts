import type { SessionView } from "./paused";

/** S10 is shown whenever the server says the session is paused for distress (C3). */
export function isDistress(v: SessionView): boolean {
  return v.state === "PAUSED_DISTRESS" || v.step.kind === "distress";
}

/** The page that shows a session in this state, used after the student leaves S10. */
export function pathFor(v: SessionView): string {
  switch (v.state) {
    case "CONFIRMATION":
      return "/check";
    case "QUIZ":
    case "TIE_BREAK":
    case "REALITY_CHECK":
      return "/quiz";
    case "BUILDING":
    case "REPORT":
    case "DONE":
      return "/report";
    case "NEW":
    case "EXPIRED":
      return "/";
    default:
      return "/chat";
  }
}
