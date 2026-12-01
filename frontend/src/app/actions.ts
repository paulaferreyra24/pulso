"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { clearSession, setSession } from "@/lib/session";

export interface FormState {
  error?: string;
  createdName?: string;
  saved?: boolean;
  /** What the user typed, sent back on error so the form is not wiped (React resets it). */
  values?: Record<string, string>;
}

const text = (form: FormData, key: string) => {
  const v = form.get(key);
  return typeof v === "string" && v.trim() !== "" ? v.trim() : undefined;
};

const keep = (form: FormData, keys: string[]) =>
  Object.fromEntries(keys.map((k) => [k, text(form, k) ?? ""]));

const message = (e: unknown) =>
  e instanceof ApiError ? e.message : "Something went wrong. Try again.";

// ── Accounts (US-09, US-10) ──────────────────────────────────────────────────

export async function signUp(_: FormState, form: FormData): Promise<FormState> {
  let session;
  try {
    session = await api.signUp({
      email: text(form, "email") ?? "",
      password: String(form.get("password") ?? ""),
      workspace_name: text(form, "workspace_name") ?? "",
    });
  } catch (e) {
    return { error: message(e), values: keep(form, ["email", "workspace_name"]) };
  }
  await setSession(session.token, session.expires_at);
  redirect("/");
}

export async function logIn(_: FormState, form: FormData): Promise<FormState> {
  let session;
  try {
    session = await api.logIn({
      email: text(form, "email") ?? "",
      password: String(form.get("password") ?? ""),
    });
  } catch (e) {
    return { error: message(e), values: keep(form, ["email"]) };
  }
  await setSession(session.token, session.expires_at);
  redirect("/");
}

export async function logOut(): Promise<void> {
  try {
    await api.logOut();
  } finally {
    await clearSession();
  }
  redirect("/login");
}

export async function saveWorkspace(_: FormState, form: FormData): Promise<FormState> {
  try {
    await api.updateWorkspace({
      name: text(form, "name") ?? "",
      slug: text(form, "slug") ?? "",
      alert_email: text(form, "alert_email") ?? null,
      telegram_chat_id: text(form, "telegram_chat_id") ?? null,
    });
  } catch (e) {
    return {
      error: message(e),
      values: keep(form, ["name", "slug", "alert_email", "telegram_chat_id"]),
    };
  }
  refresh();
  return { saved: true };
}

// ── Monitors ─────────────────────────────────────────────────────────────────

/** Creates a monitor. Validation happens in the domain; its message is shown as is (US-01 AC2). */
export async function createMonitor(_: FormState, form: FormData): Promise<FormState> {
  const interval = text(form, "interval_s");
  const body = {
    name: text(form, "name") ?? "",
    url: text(form, "url") ?? "",
    keyword: text(form, "keyword") ?? null,
    ...(interval ? { interval_s: Number(interval) } : {}),
  };
  try {
    const created = await api.create(body);
    refresh();
    return { createdName: created.name };
  } catch (e) {
    if (!(e instanceof ApiError)) throw e;
    return { error: message(e), values: keep(form, ["name", "url", "interval_s", "keyword"]) };
  }
}

export async function setPaused(id: string, paused: boolean): Promise<void> {
  await (paused ? api.pause(id) : api.resume(id));
  refresh();
}

export async function deleteMonitor(id: string): Promise<void> {
  await api.remove(id);
  redirect("/");
}
