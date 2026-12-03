import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { dataDir, loadInjection, loadPasses, loadRun, loadRunIds } from "../utils/loadData.ts";

const jsonIds = (dir: string): string[] =>
  readdirSync(path.join(dataDir, dir)).filter((f) => f.endsWith(".json")).map((f) => f.slice(0, -5)).sort();

test("loadPasses returns every pass file", () => {
  assert.deepEqual(loadPasses().map((p) => p.id).sort(), jsonIds("passes"));
});

test("loadRunIds matches the runs directory", () => {
  assert.deepEqual([...loadRunIds()].sort(), jsonIds("runs"));
});

test("loadRun reads a run by id", () => {
  const id = loadRunIds()[0];
  assert.equal(loadRun(id).run_id, id);
});

test("loadInjection returns rows", () => {
  assert.ok(loadInjection().length > 0);
});

test("everyReplayLinkHasARunFile", () => {
  const runIds = new Set(loadRunIds());
  for (const pass of loadPasses()) {
    for (const c of pass.cases) {
      if (c.has_replay) assert.ok(c.run_id && runIds.has(c.run_id), `${pass.id}: ${c.run_id}`);
    }
  }
});
