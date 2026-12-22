import type { components } from "@/lib/api-types";

export type Schemas = components["schemas"];
export type KbRow = Schemas["KbRow"];
export type KbStatus = Schemas["KbStatus"];
export type KbTableName = Schemas["KbTableName"];
export type AdminMe = Schemas["AdminMe"];
export type KbDraftInput = Schemas["KbDraftInput"];
export type ApprovalInput = Schemas["ApprovalInput"];
export type AdminUser = Schemas["AdminUser"];
export type AdminRole = Schemas["AdminRole"];
export type AuditEntry = Schemas["AuditEntry"];
export type AppConfig = Schemas["AppConfig"];
export type Metrics = Schemas["Metrics"];
export type FlaggedItem = {
  flag_id: string; level: "stress" | "self_harm"; source: "word_list" | "ai" | "both";
  masked_excerpt: string; stage?: Schemas["Stage"]; outcome?: "continued" | "later" | "start_fresh" | "none";
  reviewed?: boolean; created_on: string;
};
export type Page<T> = { items: T[]; next_cursor: string | null };
export type NewUser = { username: string; display_name: string; roles: AdminRole[] };
export type CreatedUser = { user: AdminUser; setup_token: string; setup_expires_at: string };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

/** Everything the admin screens call. `realApi` talks to /api/admin/*; `mocks/admin-mock.ts` is a fake. */
export interface AdminApi {
  login(username: string, password: string): Promise<AdminMe>;
  logout(): Promise<void>;
  me(): Promise<AdminMe>;
  listKb(table: KbTableName, q?: { status?: KbStatus; q?: string }): Promise<KbRow[]>;
  getRow(table: KbTableName, id: string): Promise<KbRow[]>;
  editRow(table: KbTableName, id: string, input: KbDraftInput): Promise<KbRow>;
  approve(table: KbTableName, id: string, version: number, input: ApprovalInput): Promise<KbRow>;
  reject(table: KbTableName, id: string, version: number, reason: string): Promise<KbRow>;
  listFlagged(cursor?: string): Promise<Page<FlaggedItem>>;
  markReviewed(flagId: string, note?: string): Promise<void>;
  listUsers(): Promise<AdminUser[]>;
  createUser(input: NewUser): Promise<CreatedUser>;
  updateUser(username: string, input: { roles?: AdminRole[]; disabled?: boolean; current_password?: string }): Promise<AdminUser>;
  listAudit(cursor?: string): Promise<Page<AuditEntry>>;
  getConfig(): Promise<AppConfig>;
  updateConfig(input: AppConfig): Promise<AppConfig>;
  getMetrics(q?: { from?: string; to?: string }): Promise<Metrics>;
}

export function createRealApi(base = ""): AdminApi {
  let csrf = "";
  async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (method !== "GET" && csrf) headers["X-CSRF-Token"] = csrf;
    const res = await fetch(base + path, { method, headers, credentials: "same-origin", body: body === undefined ? undefined : JSON.stringify(body) });
    if (res.status === 204) return undefined as T;
    const json = await res.json().catch(() => ({}));
    if (!res.ok) {
      const e = (json as { error?: { code?: string; message?: string } }).error;
      throw new ApiError(res.status, e?.code ?? "INTERNAL", e?.message ?? "");
    }
    return json as T;
  }
  const row = (t: string, id: string) => `/api/admin/kb/${t}/${encodeURIComponent(id)}`;
  return {
    login: async (username, password) => {
      const me = await call<AdminMe>("POST", "/api/admin/login", { username, password });
      csrf = me.csrf_token;
      return me;
    },
    logout: async () => {
      await call<void>("POST", "/api/admin/logout");
      csrf = "";
    },
    me: async () => {
      const me = await call<AdminMe>("GET", "/api/admin/me");
      csrf = me.csrf_token;
      return me;
    },
    listKb: async (table, q) => {
      const p = new URLSearchParams({ limit: "100" });
      if (q?.status) p.set("status", q.status);
      if (q?.q) p.set("q", q.q);
      return (await call<{ items: KbRow[] }>("GET", `/api/admin/kb/${table}?${p}`)).items;
    },
    getRow: async (t, id) => (await call<{ versions: KbRow[] }>("GET", row(t, id))).versions,
    editRow: (t, id, input) => call("PUT", row(t, id), input),
    approve: async (t, id, v, input) => (await call<{ row: KbRow }>("POST", `${row(t, id)}/versions/${v}/approve`, input)).row,
    reject: (t, id, v, reason) => call("POST", `${row(t, id)}/versions/${v}/reject`, { reason }),
    listFlagged: (cursor) => call("GET", `/api/admin/flagged-sessions?limit=50${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`),
    markReviewed: (id, note) => call("POST", `/api/admin/flagged-sessions/${encodeURIComponent(id)}/review`, note ? { note } : {}),
    listUsers: () => call("GET", "/api/admin/users"),
    createUser: (input) => call("POST", "/api/admin/users", input),
    updateUser: (u, input) => call("PUT", `/api/admin/users/${encodeURIComponent(u)}`, input),
    listAudit: (cursor) => call("GET", `/api/admin/audit-log?limit=50${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`),
    getConfig: () => call("GET", "/api/admin/config"),
    updateConfig: (input) => call("PUT", "/api/admin/config", input),
    getMetrics: (q) => {
      const p = new URLSearchParams();
      if (q?.from) p.set("from", q.from);
      if (q?.to) p.set("to", q.to);
      return call("GET", `/api/admin/metrics${p.size ? `?${p}` : ""}`);
    },
  };
}
