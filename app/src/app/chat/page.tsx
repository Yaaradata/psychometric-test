"use client";
import { useState } from "react";
import { Chat } from "@/components/Chat";
import { fakeGateway } from "@/mocks/fakeGateway";

/** DEV WIRING: uses the fake gateway until the answers endpoint is merged; then use httpGateway() + GET /api/sessions/me. */
export default function ChatPage() {
  const [gw] = useState(() => fakeGateway());
  return <Chat gateway={gw} initial={gw.initial()} />;
}
