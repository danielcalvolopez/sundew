import type { AgreementCount, PassExport, Spread } from "../types/export.ts";

const DASH = "—";

export function formatPct(x: number | null): string {
  return x === null ? DASH : `${Math.round(x * 100)}%`;
}

export function formatSpread(s: Spread | null): string {
  if (s === null) return DASH;
  if (s.min === s.max) return formatPct(s.mean);
  return `${formatPct(s.mean)} (${Math.round(s.min * 100)}–${formatPct(s.max)})`;
}

export function formatUsd(x: string): string {
  return `$${Number(x).toFixed(4)}`;
}

export function shortSha(x: string): string {
  return x.slice(0, 7);
}

export function formatCount(x: number | null): string {
  return x === null ? DASH : x.toFixed(2);
}

export function formatCountSpread(s: Spread | null): string {
  if (s === null) return DASH;
  if (s.min === s.max) return formatCount(s.mean);
  return `${formatCount(s.mean)} (${formatCount(s.min)}–${formatCount(s.max)})`;
}

export function formatAgreement(passes: PassExport[]): string {
  const counts = passes
    .map((p) => p.agreement?.overall)
    .filter((a): a is AgreementCount => a !== undefined && a.total > 0);
  const agreed = counts.reduce((s, a) => s + a.agreed, 0);
  const total = counts.reduce((s, a) => s + a.total, 0);
  return `${agreed} of ${total} (${formatPct(total > 0 ? agreed / total : null)})`;
}
