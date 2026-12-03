import assert from "node:assert/strict";
import { test } from "node:test";
import { formatAgreement, formatCount, formatCountSpread, formatPct, formatSpread, formatUsd, shortSha } from "../utils/format.ts";
import type { PassExport } from "../types/export.ts";

test("formatPct", () => {
  assert.equal(formatPct(null), "—");
  assert.equal(formatPct(0), "0%");
  assert.equal(formatPct(0.7), "70%");
});

test("formatSpread", () => {
  assert.equal(formatSpread(null), "—");
  assert.equal(formatSpread({ mean: 0.7, min: 0.7, max: 0.7 }), "70%");
  assert.equal(formatSpread({ mean: 0.7, min: 0.6, max: 0.8 }), "70% (60–80%)");
});

test("formatUsd keeps four decimals", () => {
  assert.equal(formatUsd("0.0184"), "$0.0184");
  assert.equal(formatUsd("0.01840000"), "$0.0184");
  assert.equal(formatUsd("1.5"), "$1.5000");
});

test("shortSha", () => {
  assert.equal(shortSha("bb19f6bde4d510abc"), "bb19f6b");
});

test("formatCount and formatCountSpread", () => {
  assert.equal(formatCount(null), "—");
  assert.equal(formatCount(1), "1.00");
  assert.equal(formatCountSpread(null), "—");
  assert.equal(formatCountSpread({ mean: 1, min: 1, max: 1 }), "1.00");
  assert.equal(formatCountSpread({ mean: 1 / 3, min: 0, max: 1 }), "0.33 (0.00–1.00)");
});

test("formatAgreement sums overall counts and skips empty ones", () => {
  const p = (agreement: PassExport["agreement"]) => ({ agreement }) as PassExport;
  assert.equal(formatAgreement([p({ overall: { agreed: 3, total: 4 } }), p({ overall: { agreed: 0, total: 0 } }), p(null), p({ overall: { agreed: 4, total: 4 } })]), "7 of 8 (88%)");
  assert.equal(formatAgreement([p(null)]), "0 of 0 (—)");
});
