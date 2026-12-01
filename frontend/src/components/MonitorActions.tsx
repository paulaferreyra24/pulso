"use client";

import { useTransition } from "react";
import { deleteMonitor, setPaused } from "@/app/actions";

const btn =
  "rounded-lg border border-line bg-white px-3 py-1.5 text-sm transition hover:border-fg/30 disabled:opacity-50";

export function MonitorActions({ id, paused, name }: { id: string; paused: boolean; name: string }) {
  const [pending, start] = useTransition();
  return (
    <div className="flex gap-2">
      <button disabled={pending} className={btn} onClick={() => start(() => setPaused(id, !paused))}>
        {paused ? "Resume" : "Pause"}
      </button>
      <button
        disabled={pending}
        className={`${btn} text-bad hover:border-bad/40`}
        onClick={() => {
          if (confirm(`Delete “${name}”? It disappears from the status page.`)) {
            start(() => deleteMonitor(id));
          }
        }}
      >
        Delete
      </button>
    </div>
  );
}
