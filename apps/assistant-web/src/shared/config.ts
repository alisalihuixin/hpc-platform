/**
 * Runtime config for the assistant web.
 *
 * VITE_API_BASE_URL — when set, the frontend sends to the real backend (e.g.
 * http://localhost:8000).  When unset, relative URLs are used and the Vite
 * middleware mock intercepts `/api/v1/assistant/*`.  This keeps the dev
 * experience identical in both modes.
 */

const RAW_BASE = import.meta.env.VITE_API_BASE_URL as string | undefined
const API_BASE = RAW_BASE && RAW_BASE !== '' ? RAW_BASE.replace(/\/$/, '') : ''

export const API = {
  base: API_BASE,
  stream: `${API_BASE}/api/v1/assistant/stream`,
  sessions: `${API_BASE}/api/v1/assistant/sessions`,
  sessionMessages: (id: number) => `${API_BASE}/api/v1/assistant/sessions/${id}/messages`,
  session: (id: number) => `${API_BASE}/api/v1/assistant/sessions/${id}`,
  tickets: `${API_BASE}/api/v1/assistant/tickets`,
  docs: `${API_BASE}/api/v1/assistant/docs`,
  doc: (id: string) => `${API_BASE}/api/v1/assistant/docs/${id}`,
  adminDocs: `${API_BASE}/api/v1/assistant/admin/docs`,
  adminDoc: (id: string) => `${API_BASE}/api/v1/assistant/admin/docs/${id}`,
}

export function isBackendConfigured(): boolean {
  return API_BASE !== ''
}

/** Where the dev/demo stores the JWT used by the real backend. */
export const AUTH_TOKEN_KEY = 'hpc_assistant_token'

/**
 * Attach the backend JWT when one is stored.
 *
 * There is no login screen yet (D14 kept the session store local), so the demo
 * flow is: log in via the project-1 API, then put the token in localStorage.
 * Admin pages historically used ``hpc_admin_token``; it is accepted as a
 * fallback so both entry points work with one header helper.
 */
export function authHeaders(): Record<string, string> {
  const token =
    localStorage.getItem(AUTH_TOKEN_KEY) ?? localStorage.getItem('hpc_admin_token') ?? ''
  return token ? { Authorization: `Bearer ${token}` } : {}
}
