import assert from "node:assert/strict";
import { test } from "node:test";
import { toLines } from "../utils/textLines.ts";

test("toLines flattens objects and lists to key: value lines", () => {
  assert.deepEqual(toLines({ name: "click", input: { ref: "f2" }, text: ["a", "b"] }), [
    "name: click",
    "input.ref: f2",
    "text:",
    "- a",
    "- b",
  ]);
  assert.deepEqual(toLines({}), []);
  assert.deepEqual(toLines({ ok: true, n: 3, none: null }), ["ok: true", "n: 3", "none: null"]);
});

test("toLines returns markup unchanged (React escapes it when rendered)", () => {
  const xss = ["<script>alert(1)</script>", '<img src=x onerror="alert(1)">'];
  assert.deepEqual(toLines({ text: xss }), ["text:", `- ${xss[0]}`, `- ${xss[1]}`]);
});

test("toLines splits multi-line strings so each line is its own entry", () => {
  assert.deepEqual(toLines({ t: "one\ntwo" }), ["t:", "  one", "  two"]);
});

import { describeAction } from "../utils/textLines.ts";

test("describeAction names the tool and its first argument", () => {
  assert.equal(describeAction({ tools: [{ name: "click", input: { ref: "f2" } }] }), "click 'f2'");
  assert.equal(describeAction({ tools: [{ name: "snapshot", input: {} }] }), "snapshot");
  assert.equal(describeAction({}), "no action");
});
