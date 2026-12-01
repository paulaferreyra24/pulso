import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { BadgeCard } from "@/components/BadgeCard";
import { IncidentList } from "@/components/IncidentList";
import { LatencyChart } from "@/components/LatencyChart";
import { MonitorActions } from "@/components/MonitorActions";
import { UptimeBars } from "@/components/UptimeBars";
import { Card, ErrorNote, Skeleton, Stat, StatusBadge, Uptime } from "@/components/ui";
import { api, ApiError, PUBLIC_API_URL } from "@/lib/api";
import { formatTime, outcomeLabel } from "@/lib/format";

type Window = "24h" | "7d";

async function Detail({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ window?: string }>;
}) {
  const { id } = await params;
  const window: Window = (await searchParams).window === "7d" ? "7d" : "24h";
  let data;
  try {
    data = await Promise.all([api.overview(id), api.latency(id, window), api.checks(id, 15)]);
  } catch (e) {
    if (!(e instanceof ApiError)) throw e; // let redirect() and notFound() through
    if (e instanceof ApiError && e.status === 404) notFound();
    return <ErrorNote message={e instanceof ApiError ? e.message : "Could not load monitor."} />;
  }
  const [overview, latency, checks] = data;
  const { monitor: m, uptime, latency_24h } = overview;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link href="/" className="text-sm text-muted hover:text-fg">
            ← Monitors
          </Link>
          <h1 className="mt-2 flex items-center gap-3 text-2xl font-semibold tracking-tight">
            {m.name} <StatusBadge status={m.status} />
          </h1>
          <p className="mt-1 font-mono text-sm text-muted">
            {m.method} {m.url}
          </p>
          <p className="mt-1 text-xs text-muted">
            Every {m.interval_s}s · down after {m.failure_threshold} failed checks · expects{" "}
            {m.expected_status_low}–{m.expected_status_high}
            {m.keyword && <> · keyword “{m.keyword}”</>}
          </p>
        </div>
        <MonitorActions id={m.id} paused={m.paused} name={m.name} />
      </div>

      <Card className="grid grid-cols-2 gap-6 p-5 sm:grid-cols-4">
        <Stat label="Uptime 24h">
          <Uptime value={uptime["24h"]} />
        </Stat>
        <Stat label="Uptime 7 days">
          <Uptime value={uptime["7d"]} />
        </Stat>
        <Stat label="Uptime 90 days">
          <Uptime value={uptime["90d"]} />
        </Stat>
        <Stat label="Response p50 · p95 (24h)">
          <span className="font-mono tabular-nums">
            {latency_24h
              ? `${Math.round(latency_24h.p50_ms)} · ${Math.round(latency_24h.p95_ms)} ms`
              : "—"}
          </span>
        </Stat>
      </Card>

      <Card className="p-5">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-medium">Response time</h2>
          <div className="flex rounded-lg border border-line p-0.5 text-xs">
            {(["24h", "7d"] as const).map((w) => (
              <Link
                key={w}
                href={`?window=${w}`}
                scroll={false}
                className={`rounded-md px-2.5 py-1 ${w === window ? "bg-accent-soft font-medium text-accent" : "text-muted hover:text-fg"}`}
              >
                {w === "24h" ? "24 hours" : "7 days"}
              </Link>
            ))}
          </div>
        </div>
        <LatencyChart buckets={latency} window={window} />
      </Card>

      <Card className="p-5">
        <h2 className="mb-4 font-medium">Last 90 days</h2>
        <UptimeBars daily={overview.daily_uptime} label={`Daily uptime of ${m.name}`} />
      </Card>

      <Card className="p-5">
        <h2 className="mb-4 font-medium">Uptime badge</h2>
        <BadgeCard badgeUrl={`${PUBLIC_API_URL}/badge/${m.id}.svg`} />
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="border-b border-line px-5 py-3 font-medium">Incidents</h2>
          <IncidentList incidents={overview.recent_incidents} />
        </Card>
        <Card>
          <h2 className="border-b border-line px-5 py-3 font-medium">Latest checks</h2>
          {checks.length === 0 ? (
            <p className="px-5 py-6 text-sm text-muted">Waiting for the first check…</p>
          ) : (
            <ul className="divide-y divide-line text-sm">
              {checks.map((c) => (
                <li key={c.checked_at} className="flex items-center gap-3 px-5 py-2.5">
                  <span className={`size-2 rounded-full ${c.ok ? "bg-good" : "bg-bad"}`} />
                  <span className={c.ok ? "" : "text-bad"}>
                    {outcomeLabel(c.outcome)}
                    {c.status_code !== null && ` · ${c.status_code}`}
                  </span>
                  <span className="ml-auto font-mono text-xs tabular-nums text-muted">
                    {Math.round(c.latency_ms)} ms · {formatTime(c.checked_at)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

export default function MonitorPage(props: PageProps<"/monitors/[id]">) {
  return (
    <Suspense
      fallback={
        <div className="space-y-6">
          <Skeleton className="h-20" />
          <Skeleton className="h-24" />
          <Skeleton className="h-64" />
        </div>
      }
    >
      <Detail
        params={props.params}
        searchParams={props.searchParams as Promise<{ window?: string }>}
      />
    </Suspense>
  );
}
