/**
 * Typed HTTP client for the FastAPI backend.
 *
 * Endpoint paths are checked against the generated `paths` interface, and the
 * payload/response shapes come from `components['schemas']`.
 *
 * Tokens live in `localStorage` for M1 simplicity. A production hardening step
 * is to move the refresh token into an httpOnly, SameSite=Strict cookie.
 */
import type { paths } from './schema';
import type {
  AuditLogList,
  DashboardReport,
  DiagnosisCreate,
  DiagnosisList,
  DiagnosisRead,
  DiagnosisReviewCreate,
  DiagnosisReviewRead,
  GroupCreate,
  GroupList,
  GroupRead,
  GroupUpdate,
  GroupUsageRanking,
  JobCreate,
  JobDetail,
  JobList,
  JobRead,
  JobStatus,
  LoginRequest,
  LogoutRequest,
  Message,
  MonthlyBillingReport,
  NodeCreate,
  NodeList,
  NodeRead,
  NodeStatus,
  NodeUpdate,
  QuotaList,
  QuotaRead,
  QuotaUpdate,
  RefreshRequest,
  RefreshResult,
  RunStatus,
  TelemetrySummary,
  Token,
  UserCreate,
  UserList,
  UserRead,
  UserUpdate,
  UserUsage,
} from './types';

// Origin of the API. Empty means same-origin: the generated OpenAPI paths
// already carry the `/api/v1` prefix (Caddy routes `/api/*` to the backend),
// so adding a base path here would double it.
const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? '';
export const apiBase = API_BASE;

const ACCESS_TOKEN_KEY = 'hpc.access_token';
const REFRESH_TOKEN_KEY = 'hpc.refresh_token';

// ---- endpoint table (validated against the generated OpenAPI paths) -------
export const endpoints = {
  login: '/api/v1/auth/login',
  refresh: '/api/v1/auth/refresh',
  logout: '/api/v1/auth/logout',
  me: '/api/v1/auth/me',
  users: '/api/v1/users',
  groups: '/api/v1/groups',
  nodes: '/api/v1/nodes',
  jobs: '/api/v1/jobs',
  jobsStream: '/api/v1/jobs/stream',
  quotas: '/api/v1/quotas',
  quotasMe: '/api/v1/quotas/me',
  usageMe: '/api/v1/usage/me',
  reportsMonthly: '/api/v1/reports/monthly',
  reportsDashboard: '/api/v1/reports/dashboard',
  auditLogs: '/api/v1/audit-logs',
  diagnosis: '/api/v1/diagnosis',
  telemetrySummary: '/api/v1/telemetry/summary',
} satisfies Record<string, keyof paths>;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

// ---- token storage -------------------------------------------------------
function isBrowser(): boolean {
  return typeof window !== 'undefined';
}

export function getAccessToken(): string | null {
  return isBrowser() ? window.localStorage.getItem(ACCESS_TOKEN_KEY) : null;
}

export function getRefreshToken(): string | null {
  return isBrowser() ? window.localStorage.getItem(REFRESH_TOKEN_KEY) : null;
}

export function storeTokens(tokens: Token): void {
  if (!isBrowser()) return;
  window.localStorage.setItem(ACCESS_TOKEN_KEY, tokens.access_token);
  window.localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token);
}

export function clearTokens(): void {
  if (!isBrowser()) return;
  window.localStorage.removeItem(ACCESS_TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_TOKEN_KEY);
}

// ---- core fetch ----------------------------------------------------------
async function parseError(response: Response): Promise<ApiError> {
  let detail = response.statusText || `HTTP ${response.status}`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === 'string') {
      detail = body.detail;
    } else if (Array.isArray(body.detail)) {
      // FastAPI 422: [{loc, msg, type}]. Surface the field messages.
      const messages = body.detail
        .map((item) =>
          item && typeof item === 'object' && 'msg' in item
            ? String((item as { msg: unknown }).msg)
            : null,
        )
        .filter((message): message is string => Boolean(message));
      if (messages.length > 0) detail = messages.join('；');
    }
  } catch {
    // non-JSON error body - keep the status text
  }
  return new ApiError(response.status, detail);
}

/** Serialise defined query parameters, skipping empty strings. */
function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : '';
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  withAuth = true,
  retryOn401 = true,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (withAuth) {
    const token = getAccessToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });

  if (response.status === 401 && withAuth && retryOn401 && getRefreshToken()) {
    const refreshed = await tryRefresh();
    if (refreshed) return request<T>(path, init, withAuth, false);
  }

  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Attempt a silent refresh; returns false when the refresh token is unusable. */
export async function tryRefresh(): Promise<boolean> {
  const refreshToken = getRefreshToken();
  if (!refreshToken) return false;
  try {
    const body: RefreshRequest = { refresh_token: refreshToken };
    const tokens = await request<Token>(
      endpoints.refresh,
      { method: 'POST', body: JSON.stringify(body) },
      false,
      false,
    );
    storeTokens(tokens);
    return true;
  } catch {
    clearTokens();
    return false;
  }
}

// ---- typed API surface ---------------------------------------------------
export const authApi = {
  async login(payload: LoginRequest): Promise<Token> {
    const tokens = await request<Token>(
      endpoints.login,
      { method: 'POST', body: JSON.stringify(payload) },
      false,
    );
    storeTokens(tokens);
    return tokens;
  },

  async me(): Promise<UserRead> {
    return request<UserRead>(endpoints.me);
  },

  async logout(): Promise<Message> {
    const refreshToken = getRefreshToken();
    const body: LogoutRequest = { refresh_token: refreshToken };
    try {
      return await request<Message>(endpoints.logout, {
        method: 'POST',
        body: JSON.stringify(body),
      });
    } finally {
      clearTokens();
    }
  },
};

export const usersApi = {
  async list(skip = 0, limit = 50): Promise<UserList> {
    return request<UserList>(`${endpoints.users}?skip=${skip}&limit=${limit}`);
  },

  async create(payload: UserCreate): Promise<UserRead> {
    return request<UserRead>(endpoints.users, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async update(userId: number, payload: UserUpdate): Promise<UserRead> {
    return request<UserRead>(`${endpoints.users}/${userId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },
};

// ---- F8.2 groups ---------------------------------------------------------
export const groupsApi = {
  async list(skip = 0, limit = 200): Promise<GroupList> {
    return request<GroupList>(`${endpoints.groups}${query({ skip, limit })}`);
  },

  async create(payload: GroupCreate): Promise<GroupRead> {
    return request<GroupRead>(endpoints.groups, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async update(groupId: number, payload: GroupUpdate): Promise<GroupRead> {
    return request<GroupRead>(`${endpoints.groups}/${groupId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async remove(groupId: number): Promise<void> {
    return request<void>(`${endpoints.groups}/${groupId}`, { method: 'DELETE' });
  },

  /** Replace the whole membership set (idempotent). */
  async setMembers(groupId: number, userIds: number[]): Promise<GroupRead> {
    return request<GroupRead>(`${endpoints.groups}/${groupId}/members`, {
      method: 'PUT',
      body: JSON.stringify({ user_ids: userIds }),
    });
  },
};

// ---- F4 jobs -------------------------------------------------------------
export interface JobQuery {
  status?: JobStatus;
  since?: string;
  until?: string;
  skip?: number;
  limit?: number;
}

export const jobsApi = {
  async list(params: JobQuery = {}, signal?: AbortSignal): Promise<JobList> {
    return request<JobList>(`${endpoints.jobs}${query({ ...params })}`, { signal });
  },

  async create(payload: JobCreate): Promise<JobRead> {
    return request<JobRead>(endpoints.jobs, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async get(jobId: number): Promise<JobDetail> {
    return request<JobDetail>(`${endpoints.jobs}/${jobId}`);
  },

  async cancel(jobId: number): Promise<JobRead> {
    return request<JobRead>(`${endpoints.jobs}/${jobId}/cancel`, { method: 'POST' });
  },
};

// ---- F2 nodes ------------------------------------------------------------
export const nodesApi = {
  async list(status?: NodeStatus): Promise<NodeList> {
    return request<NodeList>(`${endpoints.nodes}${query({ status, limit: 200 })}`);
  },

  async create(payload: NodeCreate): Promise<NodeRead> {
    return request<NodeRead>(endpoints.nodes, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async update(nodeId: number, payload: NodeUpdate): Promise<NodeRead> {
    return request<NodeRead>(`${endpoints.nodes}/${nodeId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async remove(nodeId: number): Promise<void> {
    return request<void>(`${endpoints.nodes}/${nodeId}`, { method: 'DELETE' });
  },
};

// ---- F3 quotas -----------------------------------------------------------
export const quotasApi = {
  async mine(): Promise<QuotaList> {
    return request<QuotaList>(endpoints.quotasMe);
  },

  async list(skip = 0, limit = 100): Promise<QuotaList> {
    return request<QuotaList>(`${endpoints.quotas}${query({ skip, limit })}`);
  },

  async update(groupId: number, payload: QuotaUpdate): Promise<QuotaRead> {
    return request<QuotaRead>(`${endpoints.quotas}/${groupId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },
};

// ---- F5 usage ------------------------------------------------------------
export interface UsageQuery {
  since?: string;
  until?: string;
}

export const usageApi = {
  async mine(params: UsageQuery = {}): Promise<UserUsage> {
    return request<UserUsage>(`${endpoints.usageMe}${query({ ...params })}`);
  },

  async groupRanking(groupId: number, params: UsageQuery = {}): Promise<GroupUsageRanking> {
    return request<GroupUsageRanking>(
      `/api/v1/usage/groups/${groupId}${query({ ...params })}`,
    );
  },
};

// ---- F6 reports ----------------------------------------------------------
export interface ReportQuery {
  user_id?: number;
  group_id?: number;
  since?: string;
  until?: string;
}

export const reportsApi = {
  async monthly(params: ReportQuery = {}): Promise<MonthlyBillingReport> {
    return request<MonthlyBillingReport>(`${endpoints.reportsMonthly}${query({ ...params })}`);
  },

  async refresh(): Promise<RefreshResult> {
    return request<RefreshResult>(`${endpoints.reportsMonthly}/refresh`, { method: 'POST' });
  },

  async dashboard(): Promise<DashboardReport> {
    return request<DashboardReport>(endpoints.reportsDashboard);
  },
};

// ---- F7 audit ------------------------------------------------------------
export interface AuditQuery {
  table_name?: string;
  record_id?: number;
  action?: 'update' | 'delete';
  changed_by?: string;
  since?: string;
  until?: string;
  skip?: number;
  limit?: number;
}

export const auditApi = {
  async list(params: AuditQuery = {}): Promise<AuditLogList> {
    return request<AuditLogList>(`${endpoints.auditLogs}${query({ ...params })}`);
  },
};

// ---- 项目② 故障诊断 -------------------------------------------------------
export interface DiagnosisQuery {
  status?: RunStatus;
  skip?: number;
  limit?: number;
}

export const diagnosisApi = {
  async list(params: DiagnosisQuery = {}, signal?: AbortSignal): Promise<DiagnosisList> {
    return request<DiagnosisList>(`${endpoints.diagnosis}${query({ ...params })}`, { signal });
  },

  async get(runId: number): Promise<DiagnosisRead> {
    return request<DiagnosisRead>(`${endpoints.diagnosis}/${runId}`);
  },

  // D63 复核回流
  async getReview(runId: number): Promise<DiagnosisReviewRead | null> {
    try {
      return await request<DiagnosisReviewRead>(`${endpoints.diagnosis}/${runId}/review`);
    } catch (err) {
      // 后端对从未 review 过的 run 返回 200 + null body（前端 JSON 解析拿不到值时降级 null）；
      // 但 FastAPI 的 response_model=None 在空 body 时浏览器 fetch 也会 resolve null，
      // 所以这里直接返回 null 即可，不抛错。
      if (err instanceof ApiError && err.status === 404) return null;
      throw err;
    }
  },

  async upsertReview(runId: number, payload: DiagnosisReviewCreate): Promise<DiagnosisReviewRead> {
    return request<DiagnosisReviewRead>(`${endpoints.diagnosis}/${runId}/review`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  // D64 eval — runs the 20-case harness + merges diagnosis_reviews
  async runEval(params: {
    mode?: 'scripted' | 'deepseek';
    model?: 'chat' | 'reasoner';
    merge_reviews?: boolean;
  }): Promise<unknown> {
    const q = new URLSearchParams();
    if (params.mode) q.set('mode', params.mode);
    if (params.model) q.set('model', params.model);
    if (params.merge_reviews !== undefined) q.set('merge_reviews', String(params.merge_reviews));
    const queryString = q.toString();
    return request<unknown>(
      `${endpoints.diagnosis}/eval${queryString ? `?${queryString}` : ''}`,
    );
  },
};

// ---- 前端监控（telemetry）------------------------------------------------
export const telemetryApi = {
  async summary(hours = 24): Promise<TelemetrySummary> {
    return request<TelemetrySummary>(`${endpoints.telemetrySummary}${query({ hours })}`);
  },
};

// ---- BFF (Next route handlers; not part of the OpenAPI contract) ----------
export interface BffUser {
  id: number;
  username: string;
  email: string;
}

export interface AdminGroupsBundle {
  groups: GroupRead[];
  users: BffUser[];
  total: number;
}

export const bffApi = {
  /** Groups + the trimmed user directory in one round trip (see route.ts). */
  async adminGroups(): Promise<AdminGroupsBundle> {
    return request<AdminGroupsBundle>('/api/bff/admin/groups');
  },
};
