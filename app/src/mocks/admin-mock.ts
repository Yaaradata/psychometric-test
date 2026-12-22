/** Fake admin API for development and tests until /api/admin/* is merged. Select with NEXT_PUBLIC_ADMIN_MOCK=1. */
import { ApiError, type AdminApi, type AdminMe, type AdminUser, type AppConfig, type AuditEntry, type FlaggedItem, type KbRow } from "@/admin/api";

export const MOCK_USERS: Record<string, AdminMe> = {
  editor: { username: "editor", display_name: "Editor", roles: ["editor"], disabled: false, csrf_token: "t1" },
  checker2: { username: "checker2", display_name: "Second checker", roles: ["fact_checker"], disabled: false, csrf_token: "t3" },
  admin: { username: "admin", display_name: "Admin", roles: ["admin"], disabled: false, csrf_token: "t4" },
  safety: { username: "safety", display_name: "Safety reviewer", roles: ["safety_reviewer"], disabled: false, csrf_token: "t5" },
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

export function seedFlags(): FlaggedItem[] {
  return Array.from({ length: 3 }, (_, i) => ({ flag_id: `00000000-0000-4000-8000-00000000000${i}`, level: i === 0 ? "self_harm" as const : "stress" as const, source: "word_list" as const, masked_excerpt: `i feel [masked] ${i}`, stage: "studying_12th" as const, outcome: "later" as const, reviewed: false, created_on: `2026-12-1${i}` }));
}

export function createMockApi(rows: KbRow[] = seedRows(), flags: FlaggedItem[] = seedFlags()): AdminApi {
  const users: AdminUser[] = Object.values(MOCK_USERS).filter((u) => u.username !== "checker2").map(({ csrf_token: _t, ...u }) => u); // eslint-disable-line @typescript-eslint/no-unused-vars
  const audit: AuditEntry[] = [{ at: "2026-12-20T10:00:00Z", actor: "checker", action: "kb_approve", target: "careers/CA_DOCTOR", detail: { version: 1 } }];
  let config: AppConfig = { release: "R1", helpline_block_id: "DS_HELPLINE", security: { app_env: "dev", ai_enabled: true, ai_global_hourly_call_limit: 500, admin_allowed_cidrs: ["127.0.0.1/32"], cookie_secure: false }, hard_limits: { attempts_per_slot: 2, max_questions: 12, conversation_seconds: 360, max_words_per_message: 25, off_topic_streak: 2, student_questions_in_chat: 3, ai_call_cap: 20, report_calls: 1, resume_days: 7 } };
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
  const needRole = (...r: string[]) => {
    const u = need();
    if (!r.some((x) => u.roles.includes(x as AdminMe["roles"][number]))) throw new ApiError(403, "FORBIDDEN", "Your role cannot do this.");
    return u;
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
    async listFlagged(cursor) {
      needRole("safety_reviewer", "admin");
      const start = cursor ? Number(cursor) : 0;
      return { items: flags.slice(start, start + 2), next_cursor: start + 2 < flags.length ? String(start + 2) : null };
    },
    async markReviewed(id) {
      needRole("safety_reviewer", "admin");
      const f = flags.find((x) => x.flag_id === id);
      if (!f) throw new ApiError(404, "NOT_FOUND", "Not found");
      f.reviewed = true;
    },
    async listUsers() { needRole("admin"); return users; },
    async createUser(input) {
      needRole("admin");
      if (users.length >= 5) throw new ApiError(409, "CONFLICT", "The team is full.");
      if (users.some((x) => x.username === input.username)) throw new ApiError(409, "CONFLICT", "That username is taken.");
      const user: AdminUser = { ...input, disabled: false, last_login_at: null };
      users.push(user);
      audit.push({ at: new Date().toISOString(), actor: need().username, action: "user_create", target: input.username });
      return { user, setup_token: "setup-once-123", setup_expires_at: "2026-12-29T10:00:00Z" };
    },
    async updateUser(username, input) {
      const u = needRole("admin");
      const t = users.find((x) => x.username === username);
      if (!t) throw new ApiError(404, "NOT_FOUND", "Not found");
      if (input.roles) {
        if (!input.current_password) throw new ApiError(422, "VALIDATION_ERROR", "Enter your password to change roles.");
        t.roles = input.roles;
      }
      if (input.disabled !== undefined) t.disabled = input.disabled;
      audit.push({ at: new Date().toISOString(), actor: u.username, action: "user_update", target: username });
      return t;
    },
    async listAudit() { needRole("fact_checker", "admin"); return { items: audit, next_cursor: null }; },
    async getConfig() { needRole("admin"); return config; },
    async updateConfig(input) { needRole("admin"); config = { ...config, release: input.release, helpline_block_id: input.helpline_block_id }; return config; },
    async getMetrics() {
      need();
      return { sessions_started: 120, finish_rate: 0.72, distress_stops: 3, ai_breaker_open: false, fallback_counts: { template_report: 4 }, security_events: [{ kind: "admin_lockout", at: "2026-12-18T09:00:00Z", count: 1 }] };
    },
  };
}
