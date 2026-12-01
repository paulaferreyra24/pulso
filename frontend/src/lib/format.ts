/** Pure formatting helpers. No React, no fetch: unit-tested in format.test.ts. */

export type Tone = "good" | "warn" | "bad" | "none";

/** Colour for an uptime percentage string as sent by the API ("99.95", or "—" for no data). */
export function uptimeTone(pct: string | null): Tone {
  if (pct === null || pct === "—") return "none";
  const v = Number(pct);
  if (Number.isNaN(v)) return "none";
  if (v >= 99.9) return "good";
  if (v >= 95) return "warn";
  return "bad";
}

/** 0 → "0s", 95 → "1m 35s", 7260 → "2h 1m", 90000 → "1d 1h". Two units at most. */
export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const units: [string, number][] = [
    ["d", 86400],
    ["h", 3600],
    ["m", 60],
    ["s", 1],
  ];
  const parts: string[] = [];
  let rest = s;
  for (const [label, size] of units) {
    const n = Math.floor(rest / size);
    if (n > 0 || (label === "s" && parts.length === 0)) parts.push(`${n}${label}`);
    rest -= n * size;
    if (parts.length === 2) break;
  }
  return parts.join(" ");
}

const OUTCOME_LABELS: Record<string, string> = {
  up: "Up",
  timeout: "Timeout",
  connection_error: "Connection error",
  dns_error: "DNS error",
  tls_error: "TLS error",
  unexpected_status: "Unexpected status",
  keyword_missing: "Keyword missing",
};

export const outcomeLabel = (outcome: string): string =>
  OUTCOME_LABELS[outcome] ?? outcome.replaceAll("_", " ");

export const STATUS_LABELS = {
  up: "Up",
  down: "Down",
  unknown: "Pending",
  paused: "Paused",
} as const;

export const OVERALL_LABELS = {
  operational: "All systems operational",
  partial_outage: "Partial outage",
  major_outage: "Major outage",
} as const;

/** "Dec 1, 14:05" in the viewer's locale-independent short format (UTC shown explicitly). */
export function formatTime(iso: string): string {
  const d = new Date(iso);
  const month = d.toLocaleString("en", { month: "short", timeZone: "UTC" });
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return `${month} ${d.getUTCDate()}, ${hh}:${mm} UTC`;
}
