import type { LatencyBucket } from "@/lib/api";
import { isolatedPoints, linePaths, niceCeiling } from "@/lib/chart";

const W = 640;
const H = 180;

/** Median and p95 over time (US-07). Gaps in data stay gaps. Rendered on the server as SVG. */
export function LatencyChart({ buckets, window }: { buckets: LatencyBucket[]; window: "24h" | "7d" }) {
  const p50 = buckets.map((b) => b.p50_ms);
  const p95 = buckets.map((b) => b.p95_ms);
  const known = [...p50, ...p95].filter((v): v is number => v !== null);
  if (known.length === 0) {
    return (
      <div className="flex h-[180px] items-center justify-center text-sm text-muted">
        No successful checks in the last {window === "24h" ? "24 hours" : "7 days"} yet.
      </div>
    );
  }
  const yMax = niceCeiling(Math.max(...known));
  const grid = [0, 0.25, 0.5, 0.75, 1];
  const first = new Date(buckets[0]!.start);
  const fmt = (d: Date) =>
    window === "24h"
      ? `${String(d.getUTCHours()).padStart(2, "0")}:00`
      : d.toLocaleString("en", { month: "short", day: "numeric", timeZone: "UTC" });

  return (
    <figure>
      <svg
        viewBox={`0 0 ${W + 60} ${H + 24}`}
        className="w-full"
        role="img"
        aria-label={`Response time over the last ${window}: median and 95th percentile`}
      >
        <g transform="translate(56 4)">
          {grid.map((g) => (
            <g key={g}>
              <line x1={0} x2={W} y1={H - g * H} y2={H - g * H} stroke="#e7e7ec" />
              <text x={-8} y={H - g * H + 4} textAnchor="end" fontSize="11" fill="#6e6e7a">
                {Math.round(g * yMax)}ms
              </text>
            </g>
          ))}
          {linePaths(p95, W, H, yMax).map((d, i) => (
            <path key={`p95-${i}`} d={d} fill="none" stroke="#c4b5fd" strokeWidth="2" />
          ))}
          {linePaths(p50, W, H, yMax).map((d, i) => (
            <path key={`p50-${i}`} d={d} fill="none" stroke="#6d28d9" strokeWidth="2.5" />
          ))}
          {isolatedPoints(p95, W, H, yMax).map((p) => (
            <circle key={`d95-${p.x}`} cx={p.x} cy={p.y} r="3.5" fill="#c4b5fd" />
          ))}
          {isolatedPoints(p50, W, H, yMax).map((p) => (
            <circle key={`d50-${p.x}`} cx={p.x} cy={p.y} r="4" fill="#6d28d9" />
          ))}
          <text x={0} y={H + 18} fontSize="11" fill="#6e6e7a">
            {fmt(first)} UTC
          </text>
          <text x={W} y={H + 18} fontSize="11" fill="#6e6e7a" textAnchor="end">
            now
          </text>
        </g>
      </svg>
      <figcaption className="mt-2 flex gap-4 text-xs text-muted">
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-accent" /> median
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-[#c4b5fd]" /> p95
        </span>
      </figcaption>
    </figure>
  );
}
