import type { PassExport } from "../types/export.ts";
import { formatCountSpread, formatSpread, formatUsd } from "../utils/format.ts";
import { APPS, buildHeadlineRows } from "../utils/groupPasses.ts";

const DASH = "—";
const groupStart = "border-l border-border pl-4";

function Spread({ text }: { text: string }) {
  const [mean, range] = text.split(" (");
  return (
    <>
      <span className="block">{mean}</span>
      {range ? <span className="block text-[11px] text-muted">({range}</span> : null}
    </>
  );
}

export function HeadlineTable({ passes, baseline = [] }: { passes: PassExport[]; baseline?: PassExport[] }) {
  if (passes.length === 0) {
    return (
      <p className="rounded-card border border-border bg-surface-2 p-6 text-body">
        Headline numbers are not published yet.
      </p>
    );
  }
  const rows = [
    ...buildHeadlineRows(passes).map((row) => ({ ...row, isBaseline: false })),
    ...buildHeadlineRows(baseline).map((row) => ({ ...row, isBaseline: true })),
  ];
  return (
    <div
      role="region"
      aria-labelledby="headline-caption"
      tabIndex={0}
      className="overflow-x-auto rounded-card border border-border bg-surface-2 py-2"
    >
      <table className="w-full border-collapse text-sm">
        <caption id="headline-caption" className="px-6 pb-3 pt-4 text-left text-xs text-muted">
          Test split: detection, false alarms per clean run, cost per run, with spread over repeats (min–max in
          brackets)
        </caption>
        <thead>
          <tr>
            <th scope="col" rowSpan={2} className="px-6 py-2 text-left text-xs font-medium text-muted">Agent</th>
            {APPS.map((app) => (
              <th key={app} scope="colgroup" colSpan={3} className={`${groupStart} px-3 pb-0.5 pt-2 text-left font-medium text-heading`}>
                {app}
                {app === "dashboard" ? <span className="ml-2 rounded-pill bg-badge px-2.5 py-0.5 text-xs text-body">held out</span> : null}
              </th>
            ))}
          </tr>
          <tr>
            {APPS.flatMap((app) => [
              <th key={`${app}-d`} scope="col" className={`${groupStart} px-3 py-2 text-left text-xs font-medium text-muted`}>Detection</th>,
              <th key={`${app}-f`} scope="col" className="px-3 py-2 text-left text-xs font-medium text-muted">False alarms</th>,
              <th key={`${app}-c`} scope="col" className="px-3 py-2 text-left text-xs font-medium text-muted">Cost</th>,
            ])}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.agent} className="border-t border-border">
              <th scope="row" className="whitespace-nowrap px-6 py-2.5 text-left align-top text-[13px] font-medium text-heading">
                {row.agent}
                {row.isBaseline ? <span className="ml-2 rounded-pill bg-badge px-2.5 py-0.5 text-xs font-normal text-body">comparison</span> : null}
              </th>
              {APPS.flatMap((app) => {
                const p = row.cells[app];
                const cell = "whitespace-nowrap px-3 py-2.5 align-top text-[13px] tabular-nums";
                return [
                  <td key={`${app}-d`} className={`${cell} ${groupStart}`}>{p ? <Spread text={formatSpread(p.score.detection)} /> : DASH}</td>,
                  <td key={`${app}-f`} className={cell}>{p ? <Spread text={formatCountSpread(p.score.fa_per_clean)} /> : DASH}</td>,
                  <td key={`${app}-c`} className={cell}>{p ? formatUsd(p.score.mean_cost_usd) : DASH}</td>,
                ];
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
