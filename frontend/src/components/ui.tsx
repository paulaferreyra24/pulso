import type { ReactNode } from "react";
import type { MonitorStatus } from "@/lib/api";
import { STATUS_LABELS, uptimeTone, type Tone } from "@/lib/format";

const STATUS_STYLE: Record<MonitorStatus, string> = {
  up: "bg-good-soft text-good",
  down: "bg-bad-soft text-bad",
  unknown: "bg-accent-soft text-accent",
  paused: "bg-line text-muted",
};

const DOT_STYLE: Record<MonitorStatus, string> = {
  up: "bg-good",
  down: "bg-bad",
  unknown: "bg-accent",
  paused: "bg-muted",
};

export function StatusBadge({ status }: { status: MonitorStatus }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${STATUS_STYLE[status]}`}
    >
      <span className="relative flex size-2">
        {status === "down" && (
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-bad opacity-60" />
        )}
        <span className={`relative inline-flex size-2 rounded-full ${DOT_STYLE[status]}`} />
      </span>
      {STATUS_LABELS[status]}
    </span>
  );
}

const TONE_TEXT: Record<Tone, string> = {
  good: "text-good",
  warn: "text-warn",
  bad: "text-bad",
  none: "text-muted",
};

export function Uptime({ value }: { value: string }) {
  return (
    <span className={`font-mono tabular-nums ${TONE_TEXT[uptimeTone(value)]}`}>
      {value}
      {value !== "—" && "%"}
    </span>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-xl border border-line bg-card ${className}`}>{children}</section>
  );
}

export function Stat({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1 text-xl font-semibold">{children}</p>
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-lg bg-line/70 ${className}`} />;
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <div className="rounded-xl border border-bad/30 bg-bad-soft px-4 py-3 text-sm text-bad">
      {message}
    </div>
  );
}
