import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { SaveState } from "./SaveState";
import { AnswerQueue } from "@/lib/answer-queue";
import { createFakeAnswerApi } from "@/mocks/fake-answer-api";
import { strings } from "@/lib/strings";

describe("SaveState", () => {
  it("shows pending while offline, banner, then Saved after reconnect", async () => {
    const api = createFakeAnswerApi();
    api.online = false;
    const q = new AnswerQueue(api.transport, {}, "ui-test");
    render(<SaveState queue={q} />);
    await act(async () => { await q.enqueue("quiz", { item_id: "I1", value: "love" }); });
    expect(await screen.findByText(strings.offline.pending)).toBeInTheDocument();
    await act(async () => { window.dispatchEvent(new Event("offline")); });
    expect(screen.getByText(strings.offline.banner)).toBeInTheDocument();
    api.online = true;
    await act(async () => { window.dispatchEvent(new Event("online")); await q.flush(); });
    expect(await screen.findByText(strings.offline.saved)).toBeInTheDocument();
    expect(screen.queryByText(strings.offline.banner)).toBeNull();
  });
});
