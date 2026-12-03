import { Fragment } from "react";
import type { PassExport } from "../types/export.ts";
import { APPS, tallyBugs } from "../utils/groupPasses.ts";

const REPEATS = 3;
const LEVELS = ["bg-surface-3", "bg-grad-1", "bg-grad-2", "bg-grad-3"];
const HELD_OUT = "dashboard";

export function BugHeatmap({ passes }: { passes: PassExport[] }) {
  const agents = [...new Set(passes.map((p) => p.header.agent_name ?? "unknown"))].sort();
  const columns = APPS.map((app) => ({
    app,
    bugs: tallyBugs(passes.filter((p) => p.header.app === app && p.header.agent_name === agents[0]))
      .map((t) => t.bugId)
      .sort(),
  }));
  const tally = (agent: string, app: string, bugId: string) =>
    tallyBugs(passes.filter((p) => p.header.agent_name === agent && p.header.app === app)).find((t) => t.bugId === bugId);

  return (
    <div>
      <div role="region" aria-label="Bugs caught, by agent version" tabIndex={0} className="relative overflow-x-auto">
        <table className="w-full min-w-[40rem] table-fixed border-separate border-spacing-0.5">
          <thead>
            <tr>
              <td className="w-24" />
              {columns.map(({ app, bugs }, group) => (
                <Fragment key={app}>
                  {group > 0 ? <td aria-hidden="true" className="w-2" /> : null}
                  <th scope="colgroup" colSpan={bugs.length} className="pb-2 pl-0.5 text-left text-sm font-medium text-heading">
                    {app}
                    <span className="ml-2 text-xs font-normal text-muted">
                      {bugs.length} bugs{app === HELD_OUT ? ", held out" : ""}
                    </span>
                  </th>
                </Fragment>
              ))}
            </tr>
            <tr className="sr-only">
              <th scope="col">Agent</th>
              {columns.map(({ app, bugs }, group) => (
                <Fragment key={app}>
                  {group > 0 ? <td aria-hidden="true" /> : null}
                  {bugs.map((b) => <th key={b} scope="col">{app} {b}</th>)}
                </Fragment>
              ))}
            </tr>
          </thead>
          <tbody>
            {agents.map((agent) => (
              <tr key={agent}>
                <th scope="row" className="whitespace-nowrap pr-4 text-left text-xs font-normal text-body">{agent}</th>
                {columns.map(({ app, bugs }, group) => (
                  <Fragment key={app}>
                    {group > 0 ? <td aria-hidden="true" /> : null}
                    {bugs.map((bugId) => {
                    const t = tally(agent, app, bugId);
                    const found = t?.found ?? 0;
                    const runs = t?.runs ?? REPEATS;
                    const label = `${found} of ${runs} runs caught ${app} ${bugId}`;
                    return (
                      <td key={bugId} title={label}>
                        <span className={`block aspect-square ${LEVELS[Math.round((found / runs) * (LEVELS.length - 1))]}`} />
                        <span className="sr-only">{label}</span>
                      </td>
                    );
                    })}
                  </Fragment>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted">
        Runs that caught the bug, out of {REPEATS}
        {LEVELS.map((level, n) => (
          <span key={level} className="flex items-center gap-1.5">
            <span aria-hidden="true" className={`size-3 ${level}`} />
            {n}
          </span>
        ))}
      </p>
    </div>
  );
}
