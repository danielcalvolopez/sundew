import Link from "next/link";
import type { PassExport } from "../types/export.ts";
import { formatCountSpread, formatSpread, formatUsd, shortSha } from "../utils/format.ts";

interface PassCasesProps {
  pass: PassExport;
  badges: string[];
}

export function PassCases({ pass, badges }: PassCasesProps) {
  const { header, score } = pass;
  const title = `${header.app} · ${header.agent_name} · harness ${shortSha(header.harness_sha ?? "unknown")}`;
  const metrics = [
    ["Detection", formatSpread(score.detection)],
    ["False alarms per clean run", formatCountSpread(score.fa_per_clean)],
    ["Cost per run", formatUsd(score.mean_cost_usd)],
    ["Cases", String(score.cases)],
  ];
  const th = "px-3 py-2 text-left text-xs font-medium text-muted";
  const td = "px-3 py-2 text-[13px] tabular-nums";
  return (
    <article aria-label={title} className="rounded-card border border-border bg-surface-2 p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <h3 className="text-base">{title}</h3>
        <div className="flex gap-2">
          {badges.map((b) => (
            <span key={b} className="rounded-pill bg-badge px-2.5 py-0.5 text-xs font-medium text-body">{b}</span>
          ))}
        </div>
      </div>
      <dl className="my-5 grid grid-cols-2 gap-4 sm:grid-cols-4">
        {metrics.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-muted">{label}</dt>
            <dd className="mt-0.5 text-xl font-medium tabular-nums text-heading">{value}</dd>
          </div>
        ))}
      </dl>
      <details className="mt-4">
        <summary className="w-fit cursor-pointer rounded text-sm text-body hover:text-heading">
          Cases ({pass.cases.length})
        </summary>
        <div className="mt-3 overflow-x-auto rounded-inner bg-surface-1">
          <table className="w-full border-collapse text-sm">
            <caption className="px-4 pb-2 pt-3 text-left text-xs text-muted">Cases of {title}</caption>
            <thead>
              <tr>
                <th scope="col" className={`${th} pl-4`}>Bug</th>
                <th scope="col" className={th}>Viewport</th>
                <th scope="col" className={th}>Repeat</th>
                <th scope="col" className={th}>Verdict</th>
                <th scope="col" className={th}>False alarms</th>
                <th scope="col" className={th}>Cost</th>
                <th scope="col" className={th}>Run</th>
              </tr>
            </thead>
            <tbody>
              {pass.cases.map((c, i) => (
                <tr key={`${c.run_id ?? "no-run"}-${i}`} className="border-t border-border">
                  <th scope="row" className="whitespace-nowrap py-2 pl-4 pr-3 text-left text-[13px] font-medium text-heading">
                    {c.bug_id ?? "clean run"}
                  </th>
                  <td className={td}>{c.viewport}</td>
                  <td className={td}>{c.repeat}</td>
                  <td className={`${td} ${c.verdict === "missed" ? "text-muted" : ""}`}>{c.verdict ?? "—"}</td>
                  <td className={td}>{c.false_alarms}</td>
                  <td className={td}>{formatUsd(c.cost_usd)}</td>
                  <td className="px-3 py-2 text-sm">
                    {c.has_replay && c.run_id ? (
                      <Link href={`/runs/${c.run_id}`} className="text-heading underline underline-offset-4">Replay</Link>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </article>
  );
}
