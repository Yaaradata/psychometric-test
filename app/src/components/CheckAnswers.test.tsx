import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
afterEach(cleanup);
import { CheckAnswers } from "./CheckAnswers";
import { mockApi, mockStep } from "@/mocks/confirm";

const click = async (el: HTMLElement) => { fireEvent.click(el); await waitFor(() => {}); };
const setup = () => {
  let done = false;
  const api = mockApi(() => (done = true));
  render(<CheckAnswers step={mockStep()} api={api} />);
  return { api, isDone: () => done };
};

describe("S4 check your answers", () => {
  it("shows three groups with chips and no Edit buttons", () => {
    setup();
    for (const g of ["About you", "Your idea", "Your plans"]) expect(screen.getByRole("heading", { name: g })).toBeInTheDocument();
    expect(screen.queryByText(/^edit$/i)).toBeNull();
  });
  it("career idea chip shows only the idea", () => {
    setup();
    expect(screen.getByRole("button", { name: /career idea, YouTuber/i })).toBeInTheDocument();
  });
  it("AC-24: alias choices come from the API", () => {
    setup();
    expect(screen.getByRole("button", { name: "Video creator" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "None of these" })).toBeInTheDocument();
  });
  it("hardest list hides what was picked as liked", async () => {
    setup();
    await click(screen.getByRole("button", { name: /Hardest subject, Biology/ }));
    const ed = screen.getByRole("group", { name: /Hardest subject/ });
    expect(within(ed).queryByRole("button", { name: "Maths" })).toBeNull();
    expect(within(ed).getByRole("button", { name: "Physics" })).toBeInTheDocument();
  });
  it("AC-25: two edits then Looks right makes only edit calls, then done", async () => {
    const { api, isDone } = setup();
    await click(screen.getByRole("button", { name: /Earning soon/ }));
    await click(within(screen.getByRole("group", { name: /Earning soon/ })).getByRole("button", { name: "No" }));
    expect(screen.getByRole("button", { name: /Earning soon, No/ })).toBeInTheDocument();
    await click(screen.getByRole("button", { name: /12th group/ }));
    await click(within(screen.getByRole("group", { name: /12th group/ })).getByRole("button", { name: "Commerce" }));
    await click(screen.getByRole("button", { name: "Looks right" }));
    expect(api.calls).toEqual(["edit:plans.earn", "edit:education.group", "done"]);
    expect(isDone()).toBe(true);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });
  it("Other words are shown as chips", () => {
    setup();
    expect(screen.getByRole("button", { name: /Hardest subject, Astronomy/ })).toBeInTheDocument();
  });
  it("multi editor starts with current picks, so adding keeps them", async () => {
    const { api } = setup();
    await click(screen.getByRole("button", { name: /Subjects you like/ }));
    const ed = screen.getByRole("group", { name: /Subjects you like/ });
    expect(within(ed).getByRole("button", { name: "Maths" })).toHaveAttribute("aria-pressed", "true");
    await click(within(ed).getByRole("button", { name: "Physics" }));
    await click(within(ed).getByRole("button", { name: "Save" }));
    expect(api.calls).toEqual(["edit:subjects.liked"]);
    expect(screen.getByRole("button", { name: /Subjects you like, Maths/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Subjects you like, Physics/ })).toBeInTheDocument();
  });
  it("no editor opens for a row with no options", async () => {
    setup();
    await click(screen.getByRole("button", { name: /career idea/i }));
    expect(screen.queryByRole("group", { name: /career idea/i })).toBeNull();
  });
  it("Looks right is sent once on a double tap", async () => {
    const { api } = setup();
    const b = screen.getByRole("button", { name: "Looks right" });
    fireEvent.click(b);
    fireEvent.click(b);
    await waitFor(() => {});
    expect(api.calls.filter((c) => c === "done")).toHaveLength(1);
  });
  it("keeps the Other words when a multi row is edited", async () => {
    const { api } = setup();
    await click(screen.getByRole("button", { name: /Hardest subject, Biology/ }));
    const ed = screen.getByRole("group", { name: /Hardest subject/ });
    expect(within(ed).getByRole("button", { name: "Other" })).toHaveAttribute("aria-pressed", "true");
    await click(within(ed).getByRole("button", { name: "Physics" }));
    await click(within(ed).getByRole("button", { name: "Save" }));
    expect(api.edits[0].value).toContain("other");
    expect(screen.getByRole("button", { name: /Hardest subject, Astronomy/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Hardest subject, Physics/ })).toBeInTheDocument();
  });
  it("a failed edit shows an alert and leaves the chips as they were", async () => {
    const { api } = setup();
    api.edit = vi.fn().mockRejectedValue(new Error("down"));
    await click(screen.getByRole("button", { name: /Earning soon/ }));
    await click(within(screen.getByRole("group", { name: /Earning soon/ })).getByRole("button", { name: "No" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/did not go through/i);
    expect(screen.getByRole("button", { name: /Earning soon, Yes/ })).toBeInTheDocument();
  });
  it("a failed Looks right shows an alert", async () => {
    const { api } = setup();
    api.done = vi.fn().mockRejectedValue(new Error("down"));
    await click(screen.getByRole("button", { name: "Looks right" }));
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });
});
