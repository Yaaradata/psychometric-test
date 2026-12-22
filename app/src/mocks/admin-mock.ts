/** Fake admin API for development and tests until /api/admin/* is merged. Select with NEXT_PUBLIC_ADMIN_MOCK=1. */
import { ApiError, type AdminApi, type AdminMe, type KbRow } from "@/admin/api";

export const MOCK_USERS: Record<string, AdminMe> = {
  editor: { username: "editor", display_name: "Editor", roles: ["editor"], disabled: false, csrf_token: "t1" },
  checker2: { username: "checker2", display_name: "Second checker", roles: ["fact_checker"], disabled: false, csrf_token: "t3" },
  checker: { username: "checker", display_name: "Fact checker", roles: ["fact_checker"], disabled: false, csrf_token: "t2" },
};

const base = { release: "R1", ai_drafted: false, source_name: "Official site", source_url_opened: false, checked_by: null, checked_on: null, approved_by: null, approved_at: null, rejected_reason: null, created_at: "2026-12-20T10:00:00Z" } as const;

export function seedRows(): KbRow[] {
  return [
    { ...base, table: "careers", id: "CA_DOCTOR", version: 1, status: "approved", data: { title: "Doctor", exam: "NEET" }, source_url: "https://example.org/doctor", approved_by: "checker", approved_at: "2026-12-19T10:00:00Z", created_by: "editor", validation: { ok: true, errors: [], warnings: [] } },
    { ...base, table: "careers", id: "CA_DOCTOR", version: 2, status: "draft", data: { title: "Doctor", exam: "NEET UG" }, source_url: "https://example.org/doctor", created_by: "editor", validation: { ok: true, errors: [], warnings: [], blocking_warnings: [{ code: "OFF_SOURCE_URL", field: "exam" }] } },
    { ...base, table: "careers", id: "CA_NURSE", version: 1, status: "draft", data: { title: "Nurse", exam: "State exam" }, source_url: "https://example.org/nurse", created_by: "editor", validation: { ok: true, errors: [], warnings: [] } },
  ];
}

export function createMockApi(rows: KbRow[] = seedRows()): AdminApi {
  let user: AdminMe | null = null;
  const need = () => {
    if (!user) throw new ApiError(401, "UNAUTHENTICATED", "");
    return user;
  };
  const find = (t: string, id: string, v: number) => {
    const r = rows.find((x) => x.table === t && x.id === id && x.version === v);
    if (!r) throw new ApiError(404, "NOT_FOUND", "Not found");
    return r;
  };
  return {
    async login(username, password) {
      const u = MOCK_USERS[username];
      if (!u || password !== "correct-horse-battery") throw new ApiError(401, "UNAUTHENTICATED", "");
      user = u;
      return u;
    },
    async logout() { user = null; },
    async me() { return need(); },
    async listKb(table, q) {
      need();
      return rows.filter((r) => r.table === table && (!q?.status || r.status === q.status) && (!q?.q || r.id.toLowerCase().includes(q.q.toLowerCase())));
    },
    async getRow(table, id) {
      need();
      return rows.filter((r) => r.table === table && r.id === id).sort((a, b) => b.version - a.version);
    },
    async editRow(table, id, input) {
      const u = need();
      const v = Math.max(...rows.filter((r) => r.table === table && r.id === id).map((r) => r.version), 0) + 1;
      const row: KbRow = { ...base, table, id, version: v, status: "draft", data: input.data, source_url: input.source_url ?? null, created_by: u.username, validation: { ok: true, errors: [], warnings: [] } };
      rows.push(row);
      return row;
    },
    async approve(table, id, version, input) {
      const u = need();
      if (!u.roles.includes("fact_checker")) throw new ApiError(403, "FORBIDDEN", "Only a fact checker can approve.");
      const r = find(table, id, version);
      if (r.created_by === u.username) throw new ApiError(403, "SELF_APPROVAL", "You wrote or last edited this row, so someone else must approve it.");
      const need_ = r.validation?.blocking_warnings?.map((w) => w.code) ?? [];
      if (need_.some((c) => !input.cleared_warnings?.includes(c))) throw new ApiError(422, "WARNINGS_NOT_CLEARED", "Clear every warning before approving.");
      rows.filter((x) => x.table === table && x.id === id && x.status === "approved").forEach((x) => { x.status = "superseded"; });
      r.status = "approved"; r.approved_by = u.username; r.approved_at = new Date().toISOString(); r.checked_on = input.checked_on; r.source_url_opened = true;
      return r;
    },
    async reject(table, id, version, reason) {
      const u = need();
      if (!u.roles.includes("fact_checker")) throw new ApiError(403, "FORBIDDEN", "Only a fact checker can reject.");
      const r = find(table, id, version);
      r.status = "rejected"; r.rejected_reason = reason;
      return r;
    },
  };
}
