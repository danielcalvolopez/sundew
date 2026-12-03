import Link from "next/link";
import { notFound } from "next/navigation";
import { FindingList } from "../../../components/FindingList.tsx";
import { Replay } from "../../../components/Replay.tsx";
import { formatUsd } from "../../../utils/format.ts";
import { loadRun, loadRunIds } from "../../../utils/loadData.ts";

export const dynamicParams = false;

export function generateStaticParams() {
  return loadRunIds().map((id) => ({ id }));
}

export default async function RunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!loadRunIds().includes(id)) notFound();
  const run = loadRun(id);
  const meta = [
    ["App", `${run.app} · ${run.viewport}`],
    ["Agent", run.agent_name ?? "unknown"],
    ["Cost", formatUsd(run.cost_usd)],
    ["Steps", String(run.steps.length)],
    ["Duration", `${run.duration_s.toFixed(1)} s`],
    ["End reason", run.end_reason],
  ];
  return (
    <div className="mx-auto max-w-5xl px-6 pb-28 pt-8">
      <Link href="/" className="text-sm text-muted no-underline hover:text-heading">← Back to the benchmark</Link>
      <header className="mb-6 mt-4">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-3xl">Run replay <span className="text-[0.8em] text-muted">{run.run_id.slice(0, 8)}</span></h1>
          {run.source === "aws" ? <span className="rounded-pill bg-badge px-2.5 py-0.5 text-xs font-medium text-body">Ran on AWS</span> : null}
        </div>
        <dl className="mt-5 flex flex-wrap gap-x-8 gap-y-2">
          {meta.map(([k, v]) => (
            <div key={k}>
              <dt className="text-xs text-muted">{k}</dt>
              <dd className="mt-0.5 text-[13px] tabular-nums text-heading">{v}</dd>
            </div>
          ))}
        </dl>
        <div className="mt-4 grid gap-1 rounded-card border border-border px-5 py-4">
          {run.bug ? (
            <>
              <p className="flex flex-wrap items-baseline gap-3">
                <span className="text-xs text-muted">Planted bug</span>
                <span className="text-sm">{run.bug.id}</span>
              </p>
              <p>{run.bug.symptom}</p>
              <p className="text-sm text-muted">Trigger: {run.bug.trigger}</p>
            </>
          ) : (
            <p>Clean run: no bug was planted.</p>
          )}
        </div>
        <details className="mt-4">
          <summary className="w-fit cursor-pointer rounded text-sm">Flows given to the agent ({run.flows.length})</summary>
          <ol className="mt-2 list-decimal pl-5 text-sm">
            {run.flows.map((flow, i) => (
              <li key={i}>{flow}</li>
            ))}
          </ol>
        </details>
      </header>
      <Replay runId={run.run_id} findings={run.findings} />
      <p className="mt-3 text-xs text-muted">
        <kbd className="rounded-sm border border-border-strong px-1.5 py-0.5">Space</kbd> play or pause ·{" "}
        <kbd className="rounded-sm border border-border-strong px-1.5 py-0.5">←</kbd>{" "}
        <kbd className="rounded-sm border border-border-strong px-1.5 py-0.5">→</kbd> previous or next step ·
        square markers are findings, placed at the step that reported them
      </p>
      <section aria-labelledby="findings-heading" className="mt-16">
        <h2 id="findings-heading" className="mb-6 text-2xl">Findings ({run.findings.length})</h2>
        <FindingList findings={run.findings} />
      </section>
    </div>
  );
}
