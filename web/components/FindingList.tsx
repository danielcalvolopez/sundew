import type { RunFinding } from "../types/export.ts";

const JUDGE_LABELS: Record<string, string> = {
  planted: "Matched the planted bug",
  preexisting: "Preexisting bug",
  false_alarm: "False alarm",
};

export function judgeLabel(label: string | null): string {
  return (label && JUDGE_LABELS[label]) || "Not judged";
}

export function FindingList({ findings }: { findings: RunFinding[] }) {
  if (findings.length === 0) return <p>The agent reported no findings.</p>;
  const dt = "text-muted";
  return (
    <div className="grid gap-4">
      {findings.map((f) => (
        <article key={f.idx} aria-labelledby={`finding-${f.idx}`} className="grid gap-4 rounded-card border border-border bg-surface-2 p-6">
          <h3 id={`finding-${f.idx}`} className="flex items-baseline gap-2.5 text-lg">
            <span aria-hidden="true" className={`size-2.5 flex-none translate-y-px ${f.step_idx === null ? "bg-surface-3" : "bg-grad-2"}`} />
            <span>Finding {f.idx + 1}: {f.title}</span>
          </h3>
          <p className="flex flex-wrap items-baseline gap-2.5 text-sm">
            <span className="rounded-pill bg-badge px-2.5 py-0.5 text-xs font-medium text-body">Judge: {judgeLabel(f.label)}</span>
            {f.rationale ? <span>{f.rationale}</span> : null}
          </p>
          <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[6rem_1fr]">
            <dt className={dt}>Step</dt>
            <dd>{f.step_idx === null ? "no step recorded" : `Step ${f.step_idx + 1}`}</dd>
            <dt className={dt}>Expected</dt>
            <dd>{f.expected}</dd>
            <dt className={dt}>Actual</dt>
            <dd>{f.actual}</dd>
            <dt className={dt}>Evidence</dt>
            <dd className="text-[13px]">{f.evidence}</dd>
            {f.url ? (
              <>
                <dt className={dt}>URL</dt>
                <dd><code className="break-all text-[13px]">{f.url}</code></dd>
              </>
            ) : null}
          </dl>
          {f.repro_steps.length > 0 ? (
            <details>
              <summary className="w-fit cursor-pointer rounded text-sm">Reproduction steps ({f.repro_steps.length})</summary>
              <ol className="mt-2 list-decimal pl-5 text-sm">
                {f.repro_steps.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ol>
            </details>
          ) : null}
        </article>
      ))}
    </div>
  );
}
