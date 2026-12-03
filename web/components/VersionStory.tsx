import type { ReactNode } from "react";
import type { PassExport } from "../types/export.ts";
import { formatCountSpread, formatSpread, formatUsd } from "../utils/format.ts";
import { taxonomyCell } from "../utils/taxonomyLabel.ts";

interface VersionStoryProps {
  name: string;
  idea: string;
  passes: PassExport[];
  children?: ReactNode;
}

export function VersionStory({ name, idea, passes, children }: VersionStoryProps) {
  const th = "px-3 py-2 text-left text-xs font-medium text-muted";
  const td = "px-3 py-2.5 text-[13px] tabular-nums";
  return (
    <article aria-label={name} className="rounded-card border border-border bg-surface-2 p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <h3 className="text-base">{name}</h3>
        <span className="rounded-pill bg-badge px-2.5 py-0.5 text-xs font-medium text-body">Seen during development</span>
      </div>
      <p className="mt-2 max-w-3xl">{idea}</p>
      <div role="region" aria-label={`${name} dev results`} tabIndex={0} className="mt-5 overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr>
              <th scope="col" className={th}>App</th>
              <th scope="col" className={th}>Detection</th>
              <th scope="col" className={th}>False alarms per clean run</th>
              <th scope="col" className={th}>Cost per run</th>
              <th scope="col" className={th}>Why it missed</th>
            </tr>
          </thead>
          <tbody>
            {passes.map((p) => (
              <tr key={p.id} className="border-t border-border">
                <th scope="row" className="py-2.5 pl-3 pr-3 text-left text-[13px] font-medium text-heading">
                  {p.header.app}
                </th>
                <td className={td}>{formatSpread(p.score.detection)}</td>
                <td className={td}>{formatCountSpread(p.score.fa_per_clean)}</td>
                <td className={td}>{formatUsd(p.score.mean_cost_usd)}</td>
                <td className="px-3 py-2.5 text-[13px]">{taxonomyCell(p)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {children ? <div className="mt-4 max-w-3xl space-y-3">{children}</div> : null}
    </article>
  );
}
