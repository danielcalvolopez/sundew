import type { PassExport } from "../types/export.ts";

export const APPS = ["conduit", "shop", "dashboard"] as const;
export type AppName = (typeof APPS)[number];

export interface HeadlineRow {
  agent: string;
  cells: Record<AppName, PassExport | null>;
}

export function groupPasses(
  allPasses: PassExport[],
  replayIds: string[] = [],
): {
  headline: PassExport[];
  dev: PassExport[];
  aws: PassExport[];
  replays: PassExport[];
  baseline: PassExport[];
} {
  const replays = allPasses.filter((p) => replayIds.includes(p.id));
  const passes = allPasses.filter((p) => !replayIds.includes(p.id));
  const local = passes.filter((p) => p.source === "local");
  return {
    headline: local.filter((p) => p.header.split === "test"),
    dev: local.filter((p) => p.header.split === "dev"),
    aws: passes.filter((p) => p.source === "aws"),
    replays,
    baseline: passes.filter((p) => p.source === "baseline"),
  };
}

export function buildHeadlineRows(headline: PassExport[]): HeadlineRow[] {
  const agents = [...new Set(headline.map((p) => p.header.agent_name ?? "unknown"))].sort();
  return agents.map((agent) => {
    const cells: Record<AppName, PassExport | null> = { conduit: null, shop: null, dashboard: null };
    for (const app of APPS) {
      cells[app] =
        headline.find((p) => (p.header.agent_name ?? "unknown") === agent && p.header.app === app) ?? null;
    }
    return { agent, cells };
  });
}

export interface BugTally {
  app: string;
  bugId: string;
  found: number;
  runs: number;
  replayRunId: string | null;
}

export function tallyBugs(passes: PassExport[]): BugTally[] {
  const byKey = new Map<string, BugTally>();
  for (const p of passes) {
    const app = p.header.app ?? "unknown";
    for (const c of p.cases) {
      if (c.bug_id === null) continue;
      const key = `${app}/${c.bug_id}`;
      const t = byKey.get(key) ?? { app, bugId: c.bug_id, found: 0, runs: 0, replayRunId: null };
      t.runs += 1;
      if (c.verdict === "found") t.found += 1;
      if (t.replayRunId === null && c.has_replay && c.run_id) t.replayRunId = c.run_id;
      byKey.set(key, t);
    }
  }
  return [...byKey.values()];
}

export function bugCount(pass: PassExport): number {
  return new Set(pass.cases.map((c) => c.bug_id).filter((id) => id !== null)).size;
}

export function headlineCounts(headline: PassExport[]): { runs: number; bugs: number } {
  return { runs: headline.reduce((n, p) => n + p.cases.length, 0), bugs: tallyBugs(headline).length };
}
