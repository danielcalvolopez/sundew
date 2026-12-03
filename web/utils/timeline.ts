import type { RunFinding, RunStep } from "../types/export.ts";

export interface Marker {
  findingIdx: number;
  stepIdx: number;
  pct: number;
}

export function runLengthMs(steps: RunStep[]): number {
  const last = steps.at(-1);
  return last ? last.started_ms + (last.duration_ms ?? 0) : 0;
}

export function stepAt(steps: RunStep[], ms: number): number {
  let found = 0;
  for (let i = 0; i < steps.length && steps[i].started_ms <= ms; i++) found = i;
  return found;
}

export function frameFor(steps: RunStep[], idx: number): string | null {
  for (let i = Math.min(idx, steps.length - 1); i >= 0; i--) {
    if (steps[i].shot !== null) return steps[i].shot;
  }
  return null;
}

export function markers(steps: RunStep[], findings: RunFinding[]): Marker[] {
  const total = runLengthMs(steps);
  if (total === 0) return [];
  return findings.flatMap((f) => {
    const step = f.step_idx === null ? undefined : steps[f.step_idx];
    return step ? [{ findingIdx: f.idx, stepIdx: step.idx, pct: (step.started_ms / total) * 100 }] : [];
  });
}
