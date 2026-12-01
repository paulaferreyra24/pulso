import Link from "next/link";
import { Suspense } from "react";
import { NewMonitorForm } from "@/components/NewMonitorForm";
import { Card, ErrorNote, Skeleton, StatusBadge, Uptime } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

async function MonitorTable() {
  let monitors;
  try {
    monitors = await api.monitors();
  } catch (e) {
    if (!(e instanceof ApiError)) throw e; // let redirect() and notFound() through
    return <ErrorNote message={e instanceof ApiError ? e.message : "Could not load monitors."} />;
  }
  if (monitors.length === 0) {
    return (
      <Card className="px-5 py-12 text-center">
        <p className="font-medium">Add your first monitor</p>
        <p className="mt-1 text-sm text-muted">Paste a URL above. Pulso checks it every minute.</p>
      </Card>
    );
  }
  const overviews = await Promise.all(monitors.map((m) => api.overview(m.id)));
  const down = monitors.filter((m) => m.status === "down").length;
  return (
    <Card className="overflow-hidden">
      <div className="flex items-center justify-between border-b border-line px-5 py-3 text-sm">
        <span className="text-muted">
          {monitors.length} monitor{monitors.length === 1 ? "" : "s"}
        </span>
        <span className={down ? "font-medium text-bad" : "text-good"}>
          {down ? `${down} down` : "All up"}
        </span>
      </div>
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-muted">
          <tr>
            <th className="px-5 py-2.5 font-normal">Monitor</th>
            <th className="px-3 py-2.5 font-normal">Status</th>
            <th className="hidden px-3 py-2.5 text-right font-normal sm:table-cell">Response (p50)</th>
            <th className="px-5 py-2.5 text-right font-normal">Uptime 24h</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {overviews.map(({ monitor: m, uptime, latency_24h }) => (
            <tr key={m.id} className="group transition hover:bg-bg">
              <td className="max-w-0 px-5 py-3.5">
                <Link href={`/monitors/${m.id}`} className="block">
                  <span className="font-medium group-hover:text-accent">{m.name}</span>
                  <span className="block truncate text-xs text-muted">{m.url}</span>
                </Link>
              </td>
              <td className="px-3 py-3.5">
                <StatusBadge status={m.status} />
              </td>
              <td className="hidden px-3 py-3.5 text-right font-mono tabular-nums text-muted sm:table-cell">
                {latency_24h ? `${Math.round(latency_24h.p50_ms)} ms` : "—"}
              </td>
              <td className="px-5 py-3.5 text-right">
                <Uptime value={uptime["24h"]} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

export default function Dashboard() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Monitors</h1>
        <p className="mt-1 text-sm text-muted">
          An incident opens only after consecutive failed checks, so one slow response never
          pages you.
        </p>
      </div>
      <Card>
        <NewMonitorForm />
      </Card>
      <Suspense fallback={<Skeleton className="h-64" />}>
        <MonitorTable />
      </Suspense>
    </div>
  );
}
