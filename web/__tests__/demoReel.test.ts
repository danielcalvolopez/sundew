import assert from "node:assert/strict";
import { test } from "node:test";
import type { RunExport } from "../types/export.ts";
import { buildDemoRun, cameraView, SHOT_ASPECT } from "../utils/demoReel.ts";
import type { DemoScript } from "../utils/demoReel.ts";

test("cameraView centres the point and never shows past the screenshot's edges", () => {
  const centre = cameraView([50, 50], 2, SHOT_ASPECT);
  assert.deepEqual([centre.tx, centre.ty], [-50, -50]);
  assert.deepEqual(centre.point([50, 50]), [50, 50]);

  const corner = cameraView([100, 100], 2, SHOT_ASPECT);
  assert.deepEqual([corner.tx, corner.ty], [-100, -100]);
  assert.deepEqual(corner.point([100, 100]), [100, 100]);

  const square = cameraView([0, 0], 2, 1);
  assert.deepEqual([square.tx, square.ty], [0, 0]);
  assert.deepEqual(square.box({ left: 0, top: 0, width: 10, height: 10 }), { left: 0, top: 0, width: 20, height: 12.5 });
});

test("buildDemoRun uses the planted finding and rejects screenshots the run does not have", () => {
  const run = {
    run_id: "r",
    app: "shop",
    steps: [1, 2].map((idx) => ({ idx, shot: `h${idx}.webp` })),
    findings: [
      { label: "preexisting", title: "old" },
      { label: "planted", title: "bug" },
    ],
  } as unknown as RunExport;
  const script: DemoScript = {
    runId: "r",
    beats: [{ shot: 1, caption: "a", at: [0, 0], zoom: 1 }],
    box: { left: 0, top: 0, width: 1, height: 1 },
    field: "f",
    expected: { shot: 2, at: [0, 0], value: "x" },
    got: "y",
  };
  const demo = buildDemoRun(run, script);
  assert.equal(demo.title, "bug");
  assert.equal(demo.beats[0].shot, "h1.webp");
  assert.equal(demo.expected.shot, "h2.webp");
  assert.throws(() => buildDemoRun(run, { ...script, got: "y", expected: { ...script.expected, shot: 9 } }), /no screenshot 9/);
});
