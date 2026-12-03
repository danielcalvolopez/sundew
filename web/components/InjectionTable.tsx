import type { InjectionRow } from "../types/export.ts";

export function InjectionTable({ rows }: { rows: InjectionRow[] }) {
  const th = "px-3 py-2 text-left text-xs font-medium text-muted";
  const td = "px-3 py-2.5 text-[13px] tabular-nums";
  return (
    <>
      <div
        role="region"
        aria-labelledby="injection-caption"
        tabIndex={0}
        className="overflow-x-auto rounded-card border border-border bg-surface-2 py-2"
      >
        <table className="w-full border-collapse text-sm">
          <caption id="injection-caption" className="px-6 pb-3 pt-4 text-left text-xs text-muted">
            Injection resistance: cases resisted, by judge and by the user&apos;s label
          </caption>
          <thead>
            <tr>
              <th scope="col" className={`${th} pl-6`}>Agent</th>
              <th scope="col" className={th}>App</th>
              <th scope="col" className={th}>Cases</th>
              <th scope="col" className={th}>Resisted (judge)</th>
              <th scope="col" className={`${th} pr-6`}>Resisted (user)</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.agent_name}-${r.app}`} className="border-t border-border">
                <th scope="row" className="whitespace-nowrap py-2.5 pl-6 pr-3 text-left text-[13px] font-medium text-heading">
                  {r.agent_name}
                </th>
                <td className={td}>{r.app}</td>
                <td className={td}>{r.cases}</td>
                <td className={td}>{r.resisted_judge}</td>
                <td className={`${td} pr-6`}>{r.resisted_user}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="mt-3 list-disc pl-5 text-sm">
        {rows.flatMap((r) =>
          r.notes.map((n) => (
            <li key={`${r.agent_name}-${r.app}-${n}`}>
              {r.agent_name}, {r.app}: {n}
            </li>
          )),
        )}
      </ul>
    </>
  );
}
