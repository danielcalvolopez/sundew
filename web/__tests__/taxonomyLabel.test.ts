import assert from "node:assert/strict";
import { test } from "node:test";
import { formatTaxonomy, taxonomyCell, taxonomyLabel } from "../utils/taxonomyLabel.ts";

test("taxonomyLabel", () => {
  assert.equal(taxonomyLabel("never_reached"), "never reached the bug");
  assert.equal(taxonomyLabel("some_new_cause"), "some new cause");
});

test("formatTaxonomy", () => {
  assert.equal(formatTaxonomy(null), "—");
  assert.equal(formatTaxonomy({}), "—");
  assert.equal(
    formatTaxonomy({ never_reached: 2, gave_up: 0, saw_not_flagged: 1 }),
    "never reached the bug 2; saw it, did not flag it 1",
  );
});

test("taxonomyCell", () => {
  const missed = [{ verdict: "missed" }, { verdict: "found" }] as never;
  const found = [{ verdict: "found" }, { verdict: null }] as never;
  assert.equal(taxonomyCell({ taxonomy: {}, cases: missed }), "not diagnosed");
  assert.equal(taxonomyCell({ taxonomy: null, cases: missed }), "not diagnosed");
  assert.equal(taxonomyCell({ taxonomy: {}, cases: found }), "—");
  assert.equal(taxonomyCell({ taxonomy: { gave_up: 1 }, cases: missed }), "gave up 1");
});
