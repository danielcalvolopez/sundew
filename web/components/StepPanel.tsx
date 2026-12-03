import type { RunFinding, RunStep } from "../types/export.ts";
import { toLines } from "../utils/textLines.ts";

interface StepPanelProps {
  step: RunStep;
  total: number;
  findings: RunFinding[];
  isPlaying: boolean;
}

function Lines({ value }: { value: Record<string, unknown> }) {
  const lines = toLines(value);
  if (lines.length === 0) return <p className="text-muted">Nothing recorded.</p>;
  return (
    <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words text-xs text-body">
      {lines.join("\n")}
    </pre>
  );
}

function hasDecision(step: RunStep): boolean {
  const text = step.decision.text;
  return Array.isArray(text) ? text.length > 0 : toLines(step.decision).length > 0;
}

export function StepPanel({ step, total, findings, isPlaying }: StepPanelProps) {
  const heading = "mb-1 text-[11px] font-medium uppercase tracking-wider text-muted";
  return (
    <div className="grid content-start gap-4 p-4 text-[13px] leading-snug">
      <p aria-live={isPlaying ? "off" : "polite"} className="font-medium tabular-nums text-heading">
        Step {step.idx + 1} of {total} · {(step.started_ms / 1000).toFixed(1)} s
      </p>
      {findings.map((f) => (
        <p key={f.idx} className="flex items-start gap-2 rounded-inner bg-surface-3 p-2.5 text-heading">
          <span aria-hidden="true" className="mt-1 size-2.5 flex-none bg-grad-2" />
          <span>Finding {f.idx + 1}: {f.title}</span>
        </p>
      ))}
      <section aria-labelledby="panel-action">
        <h2 id="panel-action" className={heading}>Action</h2>
        <Lines value={step.action} />
      </section>
      <section aria-labelledby="panel-decision">
        <h2 id="panel-decision" className={heading}>Stated decision</h2>
        {hasDecision(step) ? <Lines value={step.decision} /> : <p className="text-muted">No stated decision at this step.</p>}
      </section>
      <section aria-labelledby="panel-result">
        <h2 id="panel-result" className={heading}>Result</h2>
        <Lines value={step.result} />
      </section>
    </div>
  );
}
