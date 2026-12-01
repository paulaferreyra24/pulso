import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { SettingsForm } from "@/components/SettingsForm";
import { Card, ErrorNote, Skeleton } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

export const metadata: Metadata = { title: "Settings" };

async function Settings() {
  let me;
  try {
    me = await api.me();
  } catch (e) {
    if (!(e instanceof ApiError)) throw e; // let redirect() through
    return <ErrorNote message={e.message} />;
  }
  const path = `/s/${me.workspace.slug}`;
  return (
    <div className="space-y-6">
      <Card className="flex flex-wrap items-center justify-between gap-3 p-5">
        <div>
          <p className="text-sm font-medium">Your public status page</p>
          <p className="font-mono text-sm text-muted">{path}</p>
        </div>
        <Link
          href={path}
          target="_blank"
          className="rounded-lg border border-line px-3 py-1.5 text-sm hover:border-fg/30"
        >
          Open ↗
        </Link>
      </Card>
      <Card>
        <SettingsForm workspace={me.workspace} />
      </Card>
      <p className="text-xs text-muted">Signed in as {me.email}.</p>
    </div>
  );
}

export default function SettingsPage() {
  return (
    <div className="max-w-3xl space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
      <Suspense fallback={<Skeleton className="h-80" />}>
        <Settings />
      </Suspense>
    </div>
  );
}
