"use client";
import { Chat } from "@/components/Chat";
import { SessionGate } from "@/components/SessionGate";
import { goTo } from "@/lib/nav";
import { httpGateway, type SessionGateway } from "@/lib/session-client";

/** When the server moves the session to CONFIRMATION, the next screen is S4. */
function gateway(): SessionGateway {
  const http = httpGateway();
  return {
    async submitAnswer(req) {
      const v = await http.submitAnswer(req);
      if (v.state === "CONFIRMATION" || v.step.kind === "confirmation") goTo("/check");
      return v;
    },
  };
}

export default function ChatPage() {
  return <SessionGate>{(view) => <Chat gateway={gateway()} initial={view} />}</SessionGate>;
}
