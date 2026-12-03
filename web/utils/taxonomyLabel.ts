import type { PassExport } from "../types/export.ts";

const LABELS: Record<string, string> = {
  never_reached: "never reached the bug",
  saw_not_flagged: "saw it, did not flag it",
  flagged_wrong: "flagged the wrong thing",
  gave_up: "gave up",
  misread_flow: "misread the flow",
};

export function taxonomyLabel(key: string): string {
  return LABELS[key] ?? key.replaceAll("_", " ");
}

export function formatTaxonomy(taxonomy: Record<string, number> | null): string {
  const entries = Object.entries(taxonomy ?? {}).filter(([, n]) => n > 0);
  if (entries.length === 0) return "—";
  return entries.map(([key, n]) => `${taxonomyLabel(key)} ${n}`).join("; ");
}

export function taxonomyCell(pass: Pick<PassExport, "taxonomy" | "cases">): string {
  const text = formatTaxonomy(pass.taxonomy);
  if (text !== "—") return text;
  return pass.cases.some((c) => c.verdict === "missed") ? "not diagnosed" : "—";
}
