import type { BasketItem, Recommendation } from "./types";

export const API = process.env.NEXT_PUBLIC_API_BASE || "/api";
const TOKEN_KEY = "bis_token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try { return window.localStorage.getItem(TOKEN_KEY); } catch { return null; }
}
export function setToken(token: string | null) {
  try {
    if (token) window.localStorage.setItem(TOKEN_KEY, token);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {}
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

async function j<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, { cache: "no-store", ...init, headers });
  } catch {
    throw new ApiError("Cannot reach the BIS API server. Check that the backend is running on port 8000.", 0);
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      message = typeof body.detail === "string" ? body.detail : body.error || message;
    } catch {}
    throw new ApiError(message, response.status);
  }
  return response.json();
}

const post = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) });
const put = (body: unknown) => ({ method: "PUT", body: JSON.stringify(body) });
const enc = encodeURIComponent;

export type RecoResponse = { recommendations: Recommendation[]; not_found?: string[]; warning?: string | null; provider?: string; model?: string; query_en?: string | null };

export const api = {
  health: () => j<any>("/health"),
  metadata: () => j<any>("/metadata"),
  resolve: (q: string) => j<any>(`/resolve?q=${enc(q)}`),
  search: (query: string, opts: { limit?: number; dept?: string } = {}) =>
    j<{ standards: Recommendation[]; hits: any[]; exact: string[]; not_found: string[]; normalized: string[]; warning?: string }>(
      "/search", post({ query, limit: 12, ...opts })),
  recommend: (description: string, language = "en", top_k = 8) => j<RecoResponse>("/recommend", post({ description, language, top_k })),
  chat: (messages: { role: string; content: string }[], selected_standards: string[], language: string, session_id?: string | null) =>
    j<any>("/chat", post({ messages, selected_standards, language, session_id })),

  // Detail requests: only called from the standard page / graph, never when selecting recommendations.
  standard: (is: string) => j<any>(`/standards/${enc(is)}`),
  neighbors: (is: string, limit = 40, hierarchy = true) => j<any>(`/graph/standard/${enc(is)}/neighbors?limit=${limit}&hierarchy=${hierarchy}`),
  departments: () => j<any[]>("/departments"),
  departmentCommittees: (alias: string) => j<any>(`/departments/${enc(alias)}/committees`),
  committeeStandards: (code: string) => j<any>(`/committees/${enc(code)}/standards`),
  compare: (a: string, b: string) => j<any>(`/compare?a=${enc(a)}&b=${enc(b)}`),
  compareCandidates: (is: string) => j<any[]>(`/standards/${enc(is)}/candidates`),

  signup: (b: { name: string; email: string; password: string; organization?: string }) => j<any>("/auth/signup", post(b)),
  login: (b: { email: string; password: string }) => j<any>("/auth/login", post(b)),
  logout: () => j<any>("/auth/logout", { method: "POST" }),
  me: () => j<any>("/auth/me"),
  dashboard: () => j<any>("/dashboard"),
  chats: () => j<any[]>("/chats"),
  chatSession: (id: string) => j<any>(`/chats/${enc(id)}`),
  deleteChat: (id: string) => j<any>(`/chats/${enc(id)}`, { method: "DELETE" }),
  basket: () => j<{ items: BasketItem[] }>("/basket"),
  saveBasket: (items: BasketItem[]) => j<{ items: BasketItem[] }>("/basket", put({ items })),
  drafts: () => j<any[]>("/projects"),
  draft: (id: string) => j<any>(`/projects/${enc(id)}`),
  deleteDraft: (id: string) => j<any>(`/projects/${enc(id)}`, { method: "DELETE" }),
  saveDraft: (id: string, data: any, title: string) => j<any>(`/projects/${enc(id)}`, put({ data, title })),
  activity: (limit = 60) => j<any[]>(`/activity?limit=${limit}`),
  tenders: (kind: "generated" | "analysis" = "generated") => j<any[]>(`/tenders?kind=${kind}`),

  analyzeTender: (file: File) => { const f = new FormData(); f.append("file", file); return j<any>("/tender/analyze", { method: "POST", body: f }); },
  tender: (id: string) => j<any>(`/tender/${enc(id)}`),
  generateTender: (payload: any) => j<any>("/tender/generate", post(payload)),
  saveLatex: (id: string, latex: string) => j<any>(`/tender/${enc(id)}/latex`, put({ latex })),
  compileTender: (id: string) => j<any>(`/tender/${enc(id)}/compile`, { method: "POST" }),
  pdfUrl: (id: string, download = false) => `${API}/tender/${enc(id)}/pdf${download ? "?download=true" : ""}`,
  sourceUrl: (id: string) => `${API}/tender/${enc(id)}/source`,
};
