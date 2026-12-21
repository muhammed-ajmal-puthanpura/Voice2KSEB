/**
 * Browser-side API client.
 *
 * All requests go to same-origin /api/backend/* which Next.js rewrites to the
 * FastAPI service (see next.config.ts). The backend URL therefore never appears
 * in client code, and the admin JWT is attached here only.
 */

const BASE = "/api/backend";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

const TOKEN_KEY = "v2k_admin_token";

export const tokenStore = {
  get(): string | null {
    if (typeof window === "undefined") return null;
    return window.localStorage.getItem(TOKEN_KEY);
  },
  set(token: string) {
    window.localStorage.setItem(TOKEN_KEY, token);
  },
  clear() {
    window.localStorage.removeItem(TOKEN_KEY);
  },
};

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = tokenStore.get();
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(`${BASE}${path}`, { ...init, headers, cache: "no-store" });
  if (res.status === 401) {
    tokenStore.clear();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      window.location.href = "/login";
    }
    throw new ApiError(401, "Session expired");
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; expires_in: number; admin: import("./types").Admin }>(
      "/auth/login",
      { method: "POST", body: JSON.stringify({ email, password }) },
    ),
  me: () => request<import("./types").Admin>("/auth/me"),

  stats: (days = 14) =>
    request<import("./types").DashboardStats>(`/dashboard/stats?days=${days}`),
  calls: (limit = 50) =>
    request<import("./types").CallSession[]>(`/dashboard/calls?limit=${limit}`),
  latency: () => request<Record<string, unknown>>("/dashboard/latency"),

  complaints: (params: Record<string, string | number | undefined>) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) q.set(k, String(v));
    });
    return request<import("./types").PaginatedComplaints>(`/complaints?${q.toString()}`);
  },
  complaint: (ref: string) =>
    request<import("./types").Complaint>(`/complaints/${encodeURIComponent(ref)}`),
  complaintHistory: (ref: string) =>
    request<import("./types").ComplaintHistoryItem[]>(
      `/complaints/${encodeURIComponent(ref)}/history`,
    ),
  updateComplaintStatus: (ref: string, status: string, remarks?: string) =>
    request<import("./types").Complaint>(`/complaints/${encodeURIComponent(ref)}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status, remarks: remarks || null }),
    }),

  startCall: (callerNumber: string) =>
    request<import("./types").CallStartResponse>("/conversation/calls", {
      method: "POST",
      body: JSON.stringify({ caller_number: callerNumber, channel: "browser" }),
    }),
  endCall: (ref: string) =>
    request<{ ended: boolean }>(`/conversation/calls/${ref}/end`, { method: "POST" }),
};
