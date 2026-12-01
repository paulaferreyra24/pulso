"use client";

import { useActionState } from "react";
import { createMonitor, type FormState } from "@/app/actions";

const input =
  "w-full rounded-lg border border-line bg-white px-3 py-2 text-sm outline-none transition focus:border-accent focus:ring-2 focus:ring-accent/15";

export function NewMonitorForm() {
  const [state, action, pending] = useActionState<FormState, FormData>(createMonitor, {});
  const v = state.values ?? {};

  return (
    <form action={action} className="grid gap-3 p-5 sm:grid-cols-[1fr_2fr_auto]">
      <label className="grid gap-1 text-xs text-muted">
        Name
        <input
          name="name"
          required
          maxLength={80}
          placeholder="Portfolio"
          defaultValue={v.name}
          className={input}
        />
      </label>
      <label className="grid gap-1 text-xs text-muted">
        URL
        <input
          name="url"
          required
          placeholder="https://example.com/health"
          defaultValue={v.url}
          className={input}
        />
      </label>
      <div className="flex items-end">
        <button
          disabled={pending}
          className="w-full rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white transition hover:bg-accent/90 disabled:opacity-60"
        >
          {pending ? "Adding…" : "Add monitor"}
        </button>
      </div>
      <details className="text-xs text-muted sm:col-span-3">
        <summary className="cursor-pointer select-none hover:text-fg">Options</summary>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <label className="grid gap-1">
            Check every (seconds, minimum 30)
            <input
              name="interval_s"
              type="number"
              min={30}
              placeholder="60"
              defaultValue={v.interval_s}
              className={input}
            />
          </label>
          <label className="grid gap-1">
            Keyword that must appear (first 64 KB of the page)
            <input
              name="keyword"
              placeholder="optional"
              defaultValue={v.keyword}
              className={input}
            />
          </label>
        </div>
      </details>
      <p aria-live="polite" className="text-sm sm:col-span-3">
        {state.error && <span className="text-bad">{state.error}</span>}
        {state.createdName && (
          <span className="text-good">
            “{state.createdName}” added. Its first check runs within a minute.
          </span>
        )}
      </p>
    </form>
  );
}
