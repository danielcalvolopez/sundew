import assert from "node:assert/strict";
import { test } from "node:test";
import type { RunFinding, RunStep } from "../types/export.ts";
import { frameFor, markers, runLengthMs, stepAt } from "../utils/timeline.ts";

function step(idx: number, started_ms: number, shot: string | null): RunStep {
  return { idx, started_ms, duration_ms: 500, action: {}, decision: {}, result: {}, shot };
}

function finding(idx: number, step_idx: number | null): RunFinding {
  return {
    idx, step_idx, title: `f${idx}`, category: "c", severity: "s", expected: "", actual: "",
    url: null, evidence: "", repro_steps: [], label: null, rationale: null,
  };
}

const steps = [step(0, 1000, "a.png"), step(1, 2000, null), step(2, 3000, "c.png")];

test("runLengthMs", () => {
  assert.equal(runLengthMs([]), 0);
  assert.equal(runLengthMs(steps), 3500);
});

test("stepAt", () => {
  assert.equal(stepAt(steps, 0), 0);
  assert.equal(stepAt(steps, 999), 0);
  assert.equal(stepAt(steps, 2000), 1);
  assert.equal(stepAt(steps, 2999), 1);
  assert.equal(stepAt(steps, 99999), 2);
  assert.equal(stepAt([], 5), 0);
});

test("frameFor falls back to the nearest earlier shot", () => {
  assert.equal(frameFor(steps, 0), "a.png");
  assert.equal(frameFor(steps, 1), "a.png");
  assert.equal(frameFor(steps, 2), "c.png");
  assert.equal(frameFor([step(0, 0, null), step(1, 1, null)], 1), null);
  assert.equal(frameFor([], 0), null);
});

test("markers", () => {
  const m = markers(steps, [finding(0, 1), finding(1, 1), finding(2, null)]);
  assert.deepEqual(m.map((x) => [x.findingIdx, x.stepIdx]), [[0, 1], [1, 1]]);
  assert.equal(m[0].pct, (2000 / 3500) * 100);
  assert.deepEqual(markers([], [finding(0, 0)]), []);
  assert.deepEqual(markers([step(0, 0, null)], []), []);
});
