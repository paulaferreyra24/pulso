"use client";

import { useActionState } from "react";
import { saveWorkspace, type FormState } from "@/app/actions";
import type { Workspace } from "@/lib/api";
import { inputClass } from "./AuthForm";

export function SettingsForm({ workspace }: { workspace: Workspace }) {
  const [state, action, pending] = useActionState<FormState, FormData>(saveWorkspace, {});
  const v = state.values;
  const value = (k: keyof Workspace) => v?.[k] ?? workspace[k] ?? "";
  return (
    <form action={action} className="grid gap-5 p-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="grid gap-1 text-sm">
          Workspace name
          <input name="name" required maxLength={80} defaultValue={value("name")} className={inputClass} />
        </label>
        <label className="grid gap-1 text-sm">
          Status page address
          <div className="flex items-center overflow-hidden rounded-lg border border-line bg-bg text-sm focus-within:border-accent">
            <span className="px-3 text-muted">/s/</span>
            <input
              name="slug"
              required
              defaultValue={value("slug")}
              className="w-full bg-white px-3 py-2 outline-none"
            />
          </div>
        </label>
      </div>
      <fieldset className="grid gap-4 sm:grid-cols-2">
        <legend className="mb-2 text-sm font-medium">Where alerts go</legend>
        <label className="grid gap-1 text-sm">
          Email
          <input
            name="alert_email"
            type="email"
            placeholder="leave empty for no email alerts"
            defaultValue={value("alert_email")}
            className={inputClass}
          />
        </label>
        <label className="grid gap-1 text-sm">
          Telegram chat id
          <input
            name="telegram_chat_id"
            inputMode="numeric"
            placeholder="optional, e.g. 123456789"
            defaultValue={value("telegram_chat_id")}
            className={inputClass}
          />
          <span className="text-xs text-muted">
            Start a chat with this server&apos;s Telegram bot, then paste your chat id (you can
            get it from @userinfobot).
          </span>
        </label>
      </fieldset>
      <div className="flex items-center gap-4">
        <button
          disabled={pending}
          className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white transition hover:bg-accent/90 disabled:opacity-60"
        >
          {pending ? "Saving…" : "Save"}
        </button>
        <p aria-live="polite" className="text-sm">
          {state.error && <span className="text-bad">{state.error}</span>}
          {state.saved && <span className="text-good">Saved.</span>}
        </p>
      </div>
    </form>
  );
}
