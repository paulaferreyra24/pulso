import "server-only";

/**
 * Typed client for the Pulso API. Server-side only (ADR-0004): the browser never talks to
 * the API, so its URL stays private and no CORS is needed.
 */

const API_URL = process.env.PULSO_API_URL ?? "http://localhost:8000";

export type MonitorStatus = "unknown" | "up" | "down" | "paused";

export interface Monitor {
  id: string;
  name: string;
  url: string;
  method: string;
  interval_s: number;
  timeout_s: number;
  expected_status_low: number;
  expected_status_high: number;
  keyword: string | null;
  failure_threshold: number;
  recovery_threshold: number;
  paused: boolean;
  status: MonitorStatus;
  next_check_at: string;
  created_at: string;
}

export interface Incident {
  id: string;
  started_at: string;
  resolved_at: string | null;
  duration_s: number | null;
  cause: string;
}

export interface Overview {
  monitor: Monitor;
  uptime: { "24h": string; "7d": string; "90d": string };
  daily_uptime: (string | null)[];
  latency_24h: { p50_ms: number; p95_ms: number; samples: number } | null;
  recent_incidents: Incident[];
}

export interface Check {
  checked_at: string;
  outcome: string;
  ok: boolean;
  latency_ms: number;
  status_code: number | null;
}

export interface LatencyBucket {
  start: string;
  p50_ms: number | null;
  p95_ms: number | null;
  samples: number;
}

export interface StatusPage {
  overall: "operational" | "partial_outage" | "major_outage";
  monitors: {
    id: string;
    name: string;
    status: MonitorStatus;
    uptime_24h: string;
    uptime_90d: string;
    daily_uptime: (string | null)[];
  }[];
  incidents: (Incident & { monitor_name: string })[];
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "content-type": "application/json", ...init?.headers },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(503, "The Pulso API is not reachable. Is it running?");
  }
  if (res.status === 204) return undefined as T;
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body && typeof body.detail === "string"
        ? body.detail
        : `Request failed (${res.status})`;
    throw new ApiError(res.status, detail);
  }
  return body as T;
}

export const api = {
  monitors: () => call<Monitor[]>("/monitors"),
  overview: (id: string) => call<Overview>(`/monitors/${id}/overview`),
  checks: (id: string, limit = 20) => call<Check[]>(`/monitors/${id}/checks?limit=${limit}`),
  latency: (id: string, window: "24h" | "7d") =>
    call<LatencyBucket[]>(`/monitors/${id}/latency?window=${window}`),
  status: () => call<StatusPage>("/status"),
  create: (body: Record<string, unknown>) =>
    call<Monitor>("/monitors", { method: "POST", body: JSON.stringify(body) }),
  pause: (id: string) => call<Monitor>(`/monitors/${id}/pause`, { method: "POST" }),
  resume: (id: string) => call<Monitor>(`/monitors/${id}/resume`, { method: "POST" }),
  remove: (id: string) => call<void>(`/monitors/${id}`, { method: "DELETE" }),
};
