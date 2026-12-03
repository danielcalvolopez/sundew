import assert from "node:assert/strict";
import { test } from "node:test";
import { bugCount, buildHeadlineRows, groupPasses, tallyBugs } from "../utils/groupPasses.ts";
import { loadPasses, loadReplayOnlyIds } from "../utils/loadData.ts";
import type { PassExport } from "../types/export.ts";

function pass(id: string, source: string, split: string, agent = "v1-haiku", app = "conduit"): PassExport {
  return {
    id,
    source,
    header: { agent_name: agent, app, split } as PassExport["header"],
    score: {} as PassExport["score"],
    cases: [],
    taxonomy: null,
    agreement: null,
  };
}

test("groupPasses splits by split and source", () => {
  const g = groupPasses([
    pass("a", "local", "test"),
    pass("b", "local", "dev"),
    pass("c", "aws", "dev"),
    pass("d", "aws", "test"),
  ]);
  assert.deepEqual(g.headline.map((p) => p.id), ["a"]);
  assert.deepEqual(g.dev.map((p) => p.id), ["b"]);
  assert.deepEqual(g.aws.map((p) => p.id), ["c", "d"]);
});

test("groupPasses keeps baseline passes out of the headline and every other group", () => {
  const g = groupPasses([pass("a", "local", "test"), pass("b", "baseline", "test", "playwright-mcp-haiku")]);
  assert.deepEqual(g.baseline.map((p) => p.id), ["b"]);
  assert.deepEqual(g.headline.map((p) => p.id), ["a"]);
  assert.deepEqual([...g.dev, ...g.aws, ...g.replays], []);
});

test("buildHeadlineRows: one row per agent, cell per app, missing is null", () => {
  const rows = buildHeadlineRows([
    pass("a", "local", "test", "v2-haiku", "shop"),
    pass("b", "local", "test", "v1-haiku", "conduit"),
  ]);
  assert.deepEqual(rows.map((r) => r.agent), ["v1-haiku", "v2-haiku"]);
  assert.equal(rows[0].cells.conduit?.id, "b");
  assert.equal(rows[0].cells.shop, null);
  assert.equal(rows[1].cells.shop?.id, "a");
});

test("groupPasses puts replay-only ids in replays and nowhere else", () => {
  const g = groupPasses([pass("a", "local", "dev"), pass("b", "local", "dev"), pass("c", "aws", "dev")], ["a", "c"]);
  assert.deepEqual(g.replays.map((p) => p.id), ["a", "c"]);
  assert.deepEqual(g.dev.map((p) => p.id), ["b"]);
  assert.deepEqual(g.aws, []);
  assert.deepEqual(g.headline, []);
});

function withCases(id: string, app: string, cases: Partial<PassExport["cases"][number]>[]): PassExport {
  return { ...pass(id, "local", "test", "v1-haiku", app), cases: cases as PassExport["cases"] };
}

test("tallyBugs counts found runs per app and bug, skips clean runs, keeps the first replay", () => {
  const tallies = tallyBugs([
    withCases("a", "shop", [
      { bug_id: "t01", verdict: "missed", has_replay: true, run_id: "r1" },
      { bug_id: "t01", verdict: "found", has_replay: false, run_id: "r2" },
      { bug_id: null, verdict: null, has_replay: true, run_id: "r3" },
    ]),
    withCases("b", "dashboard", [{ bug_id: "t01", verdict: "found", has_replay: false, run_id: null }]),
  ]);
  assert.deepEqual(tallies, [
    { app: "shop", bugId: "t01", found: 1, runs: 2, replayRunId: "r1" },
    { app: "dashboard", bugId: "t01", found: 1, runs: 1, replayRunId: null },
  ]);
  assert.equal(bugCount(withCases("c", "shop", [{ bug_id: "t01" }, { bug_id: "t01" }, { bug_id: null }, { bug_id: "t02" }])), 2);
});

test("the exported headline is the nine local test passes, without the replay-only pass", () => {
  const g = groupPasses(loadPasses(), loadReplayOnlyIds());
  assert.equal(g.headline.length, 9);
  assert.equal(buildHeadlineRows(g.headline).every((r) => Object.values(r.cells).every((c) => c !== null)), true);
  assert.equal(g.headline.some((p) => loadReplayOnlyIds().includes(p.id)), false);
});
