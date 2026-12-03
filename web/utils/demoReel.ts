import type { RunExport } from "../types/export.ts";

export type Point = [x: number, y: number];

export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

interface ScriptBeat {
  shot: number;
  caption: string;
  at: Point;
  zoom: number;
}

export interface DemoScript {
  runId: string;
  beats: ScriptBeat[];
  box: Box;
  field: string;
  expected: { shot: number; at: Point; value: string };
  got: string;
}

export interface DemoBeat extends Omit<ScriptBeat, "shot"> {
  shot: string;
}

export interface DemoRun {
  id: string;
  app: string;
  title: string;
  beats: DemoBeat[];
  box: Box;
  field: string;
  expected: { shot: string; at: Point; value: string };
  got: string;
}

const beat = (shot: number, caption: string, at: Point, zoom: number): ScriptBeat => ({ shot, caption, at, zoom });

// v2-haiku test-split runs, one per app. Positions are hand-placed in percent of the 1280x800
// screenshot, because run exports hold no element coordinates.
export const DEMO_SCRIPTS: DemoScript[] = [
  {
    runId: "e8405bc0-b61d-4313-a543-355a62b3b28a",
    beats: [
      beat(21, "Opens the user list", [50, 35], 1),
      beat(22, "Filters to last name Taylor", [30, 32], 2.2),
      beat(24, "Changes only the first name", [22, 93], 2.2),
      beat(27, "The last name changed too", [30, 29], 2.2),
    ],
    box: { left: 22.5, top: 26, width: 17, height: 6 },
    field: "Last name",
    expected: { shot: 22, at: [34, 38], value: "Taylor" },
    got: "Sophia",
  },
  {
    runId: "cee53fb9-e254-4c7d-b88e-c5f929b5e539",
    beats: [
      beat(11, "Signs in and opens the shop", [50, 40], 1),
      beat(12, "Adds a Bottle. Quantity 1.", [25, 55], 2.4),
      beat(13, "Adds a Shampoo", [89, 44], 2.4),
      beat(16, "The Bottle now says 2", [25, 55], 2.4),
    ],
    box: { left: 21.5, top: 52.5, width: 7.5, height: 4.5 },
    field: "Bottle quantity",
    expected: { shot: 12, at: [25, 55], value: "1" },
    got: "2",
  },
  {
    runId: "b15d5c73-3d08-4eb0-a42f-baa85b0fbdcb",
    beats: [
      beat(25, "Signs in as demo", [85, 4], 1.8),
      beat(26, "Opens someone else's article", [40, 18], 1.8),
      beat(29, "Posts a comment", [50, 72], 1.8),
      beat(31, "Signed by author, not demo", [22, 95], 2.6),
    ],
    box: { left: 17.5, top: 92.5, width: 12.5, height: 5 },
    field: "Comment author",
    expected: { shot: 25, at: [91.5, 3.4], value: "demo" },
    got: "author",
  },
];

export function buildDemoRun(run: RunExport, script: DemoScript): DemoRun {
  const finding = run.findings.find((f) => f.label === "planted");
  if (!finding) throw new Error(`run ${run.run_id} has no planted finding`);
  const shot = (n: number) => {
    const found = run.steps.find((s) => s.idx === n)?.shot;
    if (!found) throw new Error(`run ${run.run_id} has no screenshot ${n}`);
    return found;
  };
  return {
    id: run.run_id,
    app: run.app,
    title: finding.title,
    beats: script.beats.map((b) => ({ ...b, shot: shot(b.shot) })),
    box: script.box,
    field: script.field,
    expected: { ...script.expected, shot: shot(script.expected.shot) },
    got: script.got,
  };
}

export const SHOT_ASPECT = 1280 / 800;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

// Centres `at` in a frame of `aspect`, zoomed by z, without showing past the screenshot's edges.
// tx and ty are the screenshot's translate in percent of its own size; point and box map
// screenshot percent to frame percent.
export function cameraView(at: Point, z: number, aspect: number) {
  const r = SHOT_ASPECT / aspect;
  const tx = clamp(50 - z * at[0], 100 - 100 * z, 0);
  const ty = clamp(50 * r - z * at[1], 100 * r - 100 * z, 0);
  return {
    tx,
    ty,
    point: ([x, y]: Point): Point => [tx + z * x, (ty + z * y) / r],
    box: (b: Box): Box => ({ left: tx + z * b.left, top: (ty + z * b.top) / r, width: z * b.width, height: (z * b.height) / r }),
  };
}
