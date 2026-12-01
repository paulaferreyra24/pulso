"use client";

import { useState } from "react";

/** Shows the uptime badge and the Markdown to embed it in a README (US-08). */
export function BadgeCard({ badgeUrl }: { badgeUrl: string }) {
  const markdown = `![uptime](${badgeUrl})`;
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-4">
      {/* eslint-disable-next-line @next/next/no-img-element -- external SVG served by the API */}
      <img src={badgeUrl} alt="Uptime badge" height={20} />
      <code className="min-w-0 flex-1 truncate rounded-md bg-bg px-3 py-2 font-mono text-xs">
        {markdown}
      </code>
      <button
        onClick={async () => {
          await navigator.clipboard.writeText(markdown);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        }}
        className="rounded-lg border border-line bg-white px-3 py-1.5 text-sm hover:border-fg/30"
      >
        {copied ? "Copied" : "Copy Markdown"}
      </button>
    </div>
  );
}
