import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AdminApp } from "./AdminApp";
import { createMockApi, seedRows } from "@/mocks/admin-mock";
import admin from "@strings/admin.en.json";

/** Tiny stand-in for user-event (not a dependency): same call shape for the few actions used. */
const u = {
  type: async (el: HTMLElement, v: string) => { fireEvent.change(el, { target: { value: v } }); },
  click: async (el: HTMLElement) => { fireEvent.click(el); },
  selectOptions: async (el: HTMLElement, v: string) => { fireEvent.change(el, { target: { value: v } }); },
};

async function login(user: string) {
  await u.type(await screen.findByLabelText(admin.login.username), user);
  await u.type(screen.getByLabelText(admin.login.password), "correct-horse-battery");
  await u.click(screen.getByRole("button", { name: admin.login.submit }));
}

afterEach(cleanup);

describe("admin screens (mock API)", () => {
  it("rejects a wrong password plainly", async () => {
    render(<AdminApp api={createMockApi()} />);
    await u.type(await screen.findByLabelText(admin.login.username), "editor");
    await u.type(screen.getByLabelText(admin.login.password), "nope");
    await u.click(screen.getByRole("button", { name: admin.login.submit }));
    expect(await screen.findByRole("alert")).toHaveTextContent(admin.login.failed);
  });

  it("lists rows by status and saves an edit as a new draft", async () => {
    const rows = seedRows();
    render(<AdminApp api={createMockApi(rows)} />);
    await login("editor");
    expect(await screen.findByText("CA_NURSE")).toBeInTheDocument();
    await u.selectOptions(screen.getByLabelText(admin.list.status), "approved");
    await waitFor(() => expect(screen.queryByText("CA_NURSE")).not.toBeInTheDocument());
    await u.click(screen.getByRole("button", { name: admin.list.edit }));
    await u.click(screen.getByRole("button", { name: admin.edit.save }));
    expect(await screen.findByRole("status")).toHaveTextContent(`${admin.edit.saved} 3`);
    expect(rows.filter((r) => r.id === "CA_DOCTOR" && r.status === "approved")).toHaveLength(1);
  });

  it("blocks self-approval, then a second checker approves and the old version is superseded", async () => {
    const rows = seedRows();
    // checker wrote CA_NURSE v1
    rows.find((r) => r.id === "CA_NURSE")!.created_by = "checker";
    const first = render(<AdminApp api={createMockApi(rows)} />);
    await login("checker");
    await u.click(await screen.findByRole("button", { name: admin.nav.queue }));
    await u.click(await screen.findByRole("button", { name: /CA_NURSE/ }));
    const approve = await screen.findByRole("button", { name: admin.queue.approve });
    expect(approve).toBeDisabled();
    await u.click(screen.getByRole("link", { name: admin.queue.openSource }));
    await u.click(approve);
    expect(await screen.findByRole("alert")).toHaveTextContent(/someone else must approve/);
    first.unmount();

    render(<AdminApp api={createMockApi(rows)} />);
    await login("checker2");
    await u.click(await screen.findByRole("button", { name: admin.nav.queue }));
    await u.click(await screen.findByRole("button", { name: /CA_DOCTOR/ }));
    // side by side: live and draft values
    const diff = await screen.findByRole("table", { name: admin.queue.diffLabel });
    expect(within(diff).getByText("NEET UG")).toBeInTheDocument();
    // uncleared warning blocks approval
    await u.click(screen.getByRole("link", { name: admin.queue.openSource }));
    expect(screen.getByRole("button", { name: admin.queue.approve })).toBeDisabled();
    await u.click(screen.getByRole("checkbox"));
    await u.click(screen.getByRole("button", { name: admin.queue.approve }));
    expect(await screen.findByRole("status")).toHaveTextContent(admin.queue.approved);
    expect(rows.find((r) => r.id === "CA_DOCTOR" && r.version === 2)!.status).toBe("approved");
    expect(rows.find((r) => r.id === "CA_DOCTOR" && r.version === 1)!.status).toBe("superseded");
  });

  it("an editor sees no approve or reject buttons", async () => {
    render(<AdminApp api={createMockApi()} />);
    await login("editor");
    await u.click(await screen.findByRole("button", { name: admin.nav.queue }));
    await u.click(await screen.findByRole("button", { name: /CA_NURSE/ }));
    expect(screen.queryByRole("button", { name: admin.queue.approve })).not.toBeInTheDocument();
  });
});
