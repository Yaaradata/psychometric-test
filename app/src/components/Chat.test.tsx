import { readFileSync } from "node:fs";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Chat } from "./Chat";
import { fakeGateway } from "@/mocks/fakeGateway";
import en from "@strings/en.json";

const setup = (tapOnly = false) => {
  const gw = fakeGateway({ tapOnly });
  render(<Chat gateway={gw} initial={gw.initial()} />);
  return gw;
};
const tap = async (name: string | RegExp) => { fireEvent.click(await screen.findByRole("button", { name })); };
const typeIn = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
async function toOther(typed: string) {
  await tap("In Class 12");
  await tap("Other");
  typeIn(await screen.findByLabelText(en.chat.otherLabel), typed);
  await tap(en.chat.send);
}

describe("Chat", () => {
  it("clicks through C1 to confirmation", async () => {
    setup();
    expect(screen.getByText("Question 1 of up to 12")).toBeInTheDocument();
    await tap("In Class 12");
    await tap("Commerce");
    await waitFor(() => expect(screen.getByText("Commerce", { selector: ".msg.me" })).toBeInTheDocument());
  });

  it("tap-only hides the type-instead link and box (AC-14); normal mode shows the link", async () => {
    setup(true);
    expect(screen.queryByText(en.chat.typeInstead)).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
  });
  it("normal mode offers Type instead", async () => {
    setup();
    await tap(en.chat.typeInstead);
    expect(screen.getByRole("textbox")).toBeInTheDocument();
  });

  it("501 characters cannot be sent", async () => {
    const gw = setup();
    await tap(en.chat.typeInstead);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "a".repeat(501) } });
    expect(screen.getByRole("button", { name: en.chat.send })).toBeDisabled();
    fireEvent.submit(screen.getByRole("textbox").closest("form")!);
    expect(gw.calls).toHaveLength(0);
    expect(screen.getByRole("alert")).toHaveTextContent(en.chat.tooLong);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "a".repeat(500) } });
    expect(screen.getByRole("button", { name: en.chat.send })).toBeEnabled();
  });

  it("Other: maths physics chemistry -> nearest-group offer as Yes/No buttons -> confirm", async () => {
    const gw = setup();
    await toOther("maths physics chemistry");
    expect(await screen.findByText(/The nearest groups are Maths–Biology and Maths–Computer Science/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Yes" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "No" })).toBeInTheDocument();
    await tap("No");
    expect(await screen.findByText(en.chat.keptShort)).toBeInTheDocument();
    expect(gw.calls.at(-1)).toMatchObject({ slot: "education.group.nearest", value: "no" });
  });

  it("Other with no match: P2 wording, and the words are sent", async () => {
    const gw = setup();
    await toOther("home science");
    expect(await screen.findByText(en.chat.otherKept)).toBeInTheDocument();
    expect(gw.calls.at(-1)).toMatchObject({ input: "text", text: "home science" });
  });

  it("Other: Skip keeps plain Other, and the box also opens in tap-only mode", async () => {
    const gw = setup(true);
    await tap("In Class 12");
    await tap("Other");
    expect(await screen.findByLabelText(en.chat.otherLabel)).toBeInTheDocument();
    await tap(en.chat.skip);
    await waitFor(() => expect(gw.calls.at(-1)).toMatchObject({ input: "skip" }));
  });

  it("renders text as text, never HTML", async () => {
    setup();
    await tap(en.chat.typeInstead);
    typeIn(screen.getByRole("textbox"), "<b>x</b>");
    await tap(en.chat.send);
    await waitFor(() => expect(screen.getByText("<b>x</b>", { selector: ".msg.me" })).toBeInTheDocument());
    expect(document.querySelector(".msg.me b")).toBeNull();
  });

  it("never says 'teacher can look' and every button is at least 48 px (CSS)", () => {
    expect(JSON.stringify(en)).not.toMatch(/teacher can look/i);
    const css = readFileSync("src/app/globals.css", "utf8");
    expect(css).toMatch(/\.opt\{min-height:48px/);
    expect(css).toMatch(/\.btn\{[^}]*min-height:48px/);
  });
});
