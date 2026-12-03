import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import type { InjectionRow, PassExport, RunExport } from "../types/export.ts";

export const dataDir = path.resolve(process.env.RESULTS_DIR || "../results");

function readJson<T>(...parts: string[]): T {
  return JSON.parse(readFileSync(path.join(dataDir, ...parts), "utf8")) as T;
}

function jsonIds(dir: string): string[] {
  return readdirSync(path.join(dataDir, dir))
    .filter((f) => f.endsWith(".json"))
    .map((f) => f.slice(0, -".json".length));
}

export function loadPasses(): PassExport[] {
  return jsonIds("passes").map((id) => readJson<PassExport>("passes", `${id}.json`));
}

export function loadRunIds(): string[] {
  return jsonIds("runs");
}

export function loadRun(id: string): RunExport {
  return readJson<RunExport>("runs", `${id}.json`);
}

export function loadInjection(): InjectionRow[] {
  return readJson<InjectionRow[]>("injection.json");
}

export function loadReplayOnlyIds(): string[] {
  return readJson<string[]>("replay_only.json");
}
