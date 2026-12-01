import { uptimeTone, type Tone } from "@/lib/format";

const BAR: Record<Tone, string> = {
  good: "bg-good",
  warn: "bg-warn",
  bad: "bg-bad",
  none: "bg-none",
};

/** 90 daily bars, oldest first (US-06 AC2). Hover or focus a bar to see its day and uptime. */
export function UptimeBars({ daily, label }: { daily: (string | null)[]; label: string }) {
  const days = daily.length;
  return (
    <div>
      <div className="flex h-8 items-stretch gap-[2px]" role="img" aria-label={label}>
        {daily.map((value, i) => {
          const ago = days - 1 - i;
          const day = ago === 0 ? "Today" : ago === 1 ? "Yesterday" : `${ago} days ago`;
          const tip = value === null ? `${day}: no data` : `${day}: ${value}%`;
          return (
            <span
              key={i}
              tabIndex={0}
              data-tip={tip}
              className={`bar-tip flex-1 rounded-[2px] outline-none transition-opacity hover:opacity-70 focus-visible:ring-2 focus-visible:ring-accent ${BAR[uptimeTone(value)]}`}
            />
          );
        })}
      </div>
      <div className="mt-1.5 flex justify-between text-[11px] text-muted">
        <span>{days} days ago</span>
        <span>Today</span>
      </div>
    </div>
  );
}
