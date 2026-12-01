/** Geometry for the latency chart (US-07). Pure, so it is tested without a browser. */

export interface Point {
  x: number;
  y: number;
}

/** A "nice" upper bound for the y axis: 1, 2 or 5 times a power of ten, at least `max`. */
export function niceCeiling(max: number): number {
  if (max <= 0) return 100;
  const pow = 10 ** Math.floor(Math.log10(max));
  for (const step of [1, 2, 5, 10]) if (step * pow >= max) return step * pow;
  return 10 * pow;
}

/**
 * Maps a series with gaps (null) to SVG coordinates and returns one path per continuous run,
 * so a gap in the data is a gap in the line instead of a misleading straight segment.
 */
export function linePaths(
  values: (number | null)[],
  width: number,
  height: number,
  yMax: number,
): string[] {
  const n = values.length;
  if (n === 0) return [];
  const x = (i: number) => (n === 1 ? width / 2 : (i / (n - 1)) * width);
  const y = (v: number) => height - (Math.min(v, yMax) / yMax) * height;
  const paths: string[] = [];
  let current: Point[] = [];
  const flush = () => {
    if (current.length > 0) {
      paths.push(
        current.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" "),
      );
    }
    current = [];
  };
  values.forEach((v, i) => {
    if (v === null) flush();
    else current.push({ x: x(i), y: y(v) });
  });
  flush();
  return paths;
}

/**
 * Points with no neighbour on either side. A one-point run produces no visible line,
 * so the chart draws these as dots (found when a new monitor had data in one bucket only).
 */
export function isolatedPoints(
  values: (number | null)[],
  width: number,
  height: number,
  yMax: number,
): Point[] {
  const n = values.length;
  const x = (i: number) => (n === 1 ? width / 2 : (i / (n - 1)) * width);
  const y = (v: number) => height - (Math.min(v, yMax) / yMax) * height;
  const out: Point[] = [];
  values.forEach((v, i) => {
    const prev = i > 0 ? values[i - 1] : null;
    const next = i < n - 1 ? values[i + 1] : null;
    if (v !== null && prev === null && next === null) out.push({ x: x(i), y: y(v) });
  });
  return out;
}
