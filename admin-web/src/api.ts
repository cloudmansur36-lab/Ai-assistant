/** Typed API client for the admin dashboard. */

const TOKEN_KEY = "robinx.admin.token";

export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init.headers || {}),
    },
  });
  const text = await response.text();
  const body = text ? JSON.parse(text) : {};
  if (!response.ok) {
    const err = body?.error ?? {};
    throw new ApiError(response.status, err.code ?? "http_error", err.message ?? "Request failed");
  }
  return body as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; refresh_token: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  overview: () => request<Overview>("/admin/overview"),
  users: () => request<AdminUser[]>("/admin/users"),
  calls: (status?: string) =>
    request<AdminCall[]>(`/admin/calls${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  audit: () => request<AuditEntry[]>("/admin/audit?limit=100"),
  abuse: () => request<AbuseReport>("/admin/abuse"),
  usage: () => request<{ by_kind: KindUsage[] }>("/admin/usage"),
  suspend: (userId: string, suspend: boolean) =>
    request<{ message: string }>(`/admin/users/${userId}/suspend?suspend=${suspend}`, {
      method: "POST",
    }),
  retention: () =>
    request<{ message: string }>("/admin/retention/run", { method: "POST" }),
  transcript: (callId: string, purpose: string) =>
    request<{ purpose: string; segments: TranscriptSegment[] }>(
      `/admin/calls/${callId}/transcript?purpose=${encodeURIComponent(purpose)}`
    ),
};

export interface Overview {
  users: number;
  calls_24h: number;
  active_sessions: number;
  failed_calls_24h: number;
  telephony: {
    active: string;
    capabilities: Record<string, unknown>;
    matrix: Record<string, Record<string, unknown>>;
  };
  ai: { enabled: boolean; live_model: string; reasoning_model: string };
  env: string;
}

export interface AdminUser {
  id: string;
  email: string;
  display_name: string;
  plan: string;
  role: string;
  is_active: boolean;
  is_deleted: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AdminCall {
  id: string;
  user_id: string;
  from_masked: string;
  status: string;
  provider: string;
  language: string | null;
  intent: string | null;
  urgency: string | null;
  duration_seconds: number;
  created_at: string;
  takeover_state: string;
}

export interface AuditEntry {
  id: string;
  action: string;
  actor: string;
  user_id: string | null;
  target: string | null;
  meta: Record<string, unknown>;
  ip: string | null;
  created_at: string;
}

export interface AbuseReport {
  flagged_calls: { id: string; from_masked: string; score: number }[];
  ai_minutes_24h: number;
}

export interface KindUsage {
  kind: string;
  minutes: number;
  cost_paise: number;
}

export interface TranscriptSegment {
  seq: number;
  speaker: string;
  text: string;
  language: string | null;
}
