import Link from "next/link";
import type { PassExport } from "../types/export.ts";

export function ReplayList({ passes }: { passes: PassExport[] }) {
  return (
    <ul className="grid gap-4">
      {passes.map((pass) => (
        <li key={pass.id} className="rounded-card border border-border bg-surface-2 p-6">
          <h3 className="mb-3 text-base">
            {pass.header.app} · {pass.header.agent_name}
          </h3>
          <ul className="space-y-1 text-[13px]">
            {pass.cases
              .filter((c) => c.has_replay && c.run_id)
              .map((c) => (
                <li key={c.run_id}>
                  <Link href={`/runs/${c.run_id}`} className="text-heading underline underline-offset-4">
                    {pass.header.app} · {c.viewport} · {c.bug_id ?? "clean"}
                  </Link>
                </li>
              ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}
