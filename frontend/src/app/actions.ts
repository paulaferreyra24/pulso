"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { api, ApiError } from "@/lib/api";

export interface FormState {
  error?: string;
  createdName?: string;
  /** What the user typed, sent back on error so the form is not wiped (React resets it). */
  values?: Record<string, string>;
}

const text = (form: FormData, key: string) => {
  const v = form.get(key);
  return typeof v === "string" && v.trim() !== "" ? v.trim() : undefined;
};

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
    const values = Object.fromEntries(
      ["name", "url", "interval_s", "keyword"].map((k) => [k, text(form, k) ?? ""]),
    );
    return {
      error: e instanceof ApiError ? e.message : "Something went wrong. Try again.",
      values,
    };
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
