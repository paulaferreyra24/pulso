import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { IncidentList } from "@/components/IncidentList";
import { UptimeBars } from "@/components/UptimeBars";
import { Card, ErrorNote, Skeleton, StatusBadge, Uptime } from "@/components/ui";
import { api, ApiError, type StatusPage } from "@/lib/api";
import { OVERALL_LABELS } from "@/lib/format";

export const metadata: Metadata = { title: "Status" };

const BANNER: Record<StatusPage["overall"], string> = {
  operational: "bg-good text-white",
  partial_outage: "bg-warn text-white",
  major_outage: "bg-bad text-white",
};

/** Public status page (US-06). Shows names and history, never URLs (see the API). */
async function PublicStatus({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  let page: StatusPage;
  try {
    page = await api.status(slug);
  } catch (e) {
    if (!(e instanceof ApiError)) throw e; // let redirect() and notFound() through
    if (e.status === 404) notFound();
    return <ErrorNote message={e instanceof ApiError ? e.message : "Status unavailable."} />;
  }
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">{page.workspace_name} status</h1>
      <div className={`rounded-xl px-6 py-5 ${BANNER[page.overall]}`}>
        <p className="text-lg font-semibold">{OVERALL_LABELS[page.overall]}</p>
        <p className="text-sm opacity-90">
          {page.monitors.length} service{page.monitors.length === 1 ? "" : "s"} monitored
        </p>
      </div>

      <Card className="divide-y divide-line">
        {page.monitors.map((m) => (
          <div key={m.id} className="space-y-3 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium">{m.name}</span>
              <span className="flex items-center gap-3 text-sm">
                <span className="text-muted">
                  <Uptime value={m.uptime_90d} /> uptime, 90 days
                </span>
                <StatusBadge status={m.status} />
              </span>
            </div>
            <UptimeBars daily={m.daily_uptime} label={`Daily uptime of ${m.name}`} />
          </div>
        ))}
        {page.monitors.length === 0 && (
          <p className="p-5 text-sm text-muted">No services are being monitored yet.</p>
        )}
      </Card>

      <Card>
        <h2 className="border-b border-line px-5 py-3 font-medium">Recent incidents</h2>
        <IncidentList incidents={page.incidents} withMonitor />
      </Card>
    </div>
  );
}

export default function StatusPageRoute(props: PageProps<"/s/[slug]">) {
  return (
    <div>
      <Suspense
        fallback={
          <div className="space-y-6">
            <Skeleton className="h-8 w-64" />
            <Skeleton className="h-20" />
            <Skeleton className="h-72" />
          </div>
        }
      >
        <PublicStatus params={props.params} />
      </Suspense>
      <p className="mt-8 text-center text-xs text-muted">
        Uptime is computed from incidents and truncated, never rounded up. Powered by Pulso.
      </p>
    </div>
  );
}
