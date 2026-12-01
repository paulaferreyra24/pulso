import { describe, expect, it } from "vitest";
import { isolatedPoints, linePaths, niceCeiling } from "./chart";
import { formatDuration, formatTime, outcomeLabel, uptimeTone } from "./format";

describe("uptimeTone", () => {
  it.each([
    ["100.00", "good"],
    ["99.90", "good"],
    ["99.89", "warn"],
    ["95.00", "warn"],
    ["94.99", "bad"],
    ["—", "none"],
    [null, "none"],
  ] as const)("%s → %s", (pct, tone) => expect(uptimeTone(pct)).toBe(tone));
});

describe("formatDuration", () => {
  it.each([
    [0, "0s"],
    [45, "45s"],
    [95, "1m 35s"],
    [3600, "1h"],
    [7260, "2h 1m"],
    [90061, "1d 1h"],
  ])("%i s → %s", (s, text) => expect(formatDuration(s)).toBe(text));
});

describe("labels and times", () => {
  it("labels outcomes for humans", () => {
    expect(outcomeLabel("dns_error")).toBe("DNS error");
    expect(outcomeLabel("something_new")).toBe("something new");
  });

  it("formats times in UTC", () => {
    expect(formatTime("2026-12-01T09:05:00Z")).toBe("Dec 1, 09:05 UTC");
  });
});

describe("chart geometry", () => {
  it("picks a nice ceiling", () => {
    expect(niceCeiling(87)).toBe(100);
    expect(niceCeiling(130)).toBe(200);
    expect(niceCeiling(420)).toBe(500);
    expect(niceCeiling(0)).toBe(100);
  });

  it("breaks the line at gaps instead of bridging them", () => {
    const paths = linePaths([10, 20, null, 30, 40], 400, 100, 40);
    expect(paths).toHaveLength(2);
    expect(paths[0]).toBe("M0.0,75.0 L100.0,50.0");
    expect(paths[1]).toBe("M300.0,25.0 L400.0,0.0");
  });

  it("finds points that a line cannot show", () => {
    const pts = isolatedPoints([null, null, 20, null, 10, 10], 500, 100, 40);
    expect(pts).toEqual([{ x: 200, y: 50 }]);
    expect(isolatedPoints([null, 30], 100, 100, 40)).toEqual([{ x: 100, y: 25 }]);
  });

  it("clips values above the ceiling", () => {
    expect(linePaths([80], 100, 100, 40)[0]).toBe("M50.0,0.0");
  });
});
