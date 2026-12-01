import type { Incident } from "@/lib/api";
import { formatDuration, formatTime, outcomeLabel } from "@/lib/format";

export function IncidentList({
  incidents,
  withMonitor = false,
}: {
  incidents: (Incident & { monitor_name?: string })[];
  withMonitor?: boolean;
}) {
  if (incidents.length === 0) {
    return <p className="px-5 py-6 text-sm text-muted">No incidents. Quiet is good.</p>;
  }
  return (
    <ul className="divide-y divide-line">
      {incidents.map((i) => (
        <li key={i.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3.5 text-sm">
          <span
            className={`size-2 rounded-full ${i.resolved_at ? "bg-good" : "animate-pulse bg-bad"}`}
          />
          {withMonitor && <span className="font-medium">{i.monitor_name}</span>}
          <span className="text-muted">{outcomeLabel(i.cause)}</span>
          <span className="ml-auto text-muted">
            {formatTime(i.started_at)} ·{" "}
            {i.resolved_at ? (
              <>lasted {formatDuration(i.duration_s ?? 0)}</>
            ) : (
              <span className="font-medium text-bad">ongoing</span>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}
