import Link from "next/link";
import type { ReactNode } from "react";
import { BugHeatmap } from "../components/BugHeatmap.tsx";
import { DemoReel } from "../components/DemoReel.tsx";
import { HeadlineTable } from "../components/HeadlineTable.tsx";
import { PassCases } from "../components/PassCases.tsx";
import { ReplayList } from "../components/ReplayList.tsx";
import { groupPasses, tallyBugs } from "../utils/groupPasses.ts";
import { loadPasses, loadReplayOnlyIds, loadRun } from "../utils/loadData.ts";
import { buildDemoRun, DEMO_SCRIPTS } from "../utils/demoReel.ts";

const container = "mx-auto max-w-5xl px-6";
const tile = "min-w-0 rounded-card border border-border bg-surface-2 p-6 md:p-8";
const pill = "inline-flex h-11 items-center rounded-pill px-5 text-[15px] font-medium no-underline transition-transform duration-150 ease-press active:scale-96";

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className="group border-t border-border">
      <summary className="flex cursor-pointer list-none items-center justify-between py-5 text-lg text-heading">
        {title}
        <span aria-hidden="true" className="text-muted transition-transform duration-150 group-open:rotate-45">+</span>
      </summary>
      <div className="grid grid-cols-1 gap-4 pb-8">{children}</div>
    </details>
  );
}

export default function Home() {
  const { headline, dev, aws, replays, baseline } = groupPasses(loadPasses(), loadReplayOnlyIds());
  const demoRuns = DEMO_SCRIPTS.map((script) => buildDemoRun(loadRun(script.runId), script));

  const runs = headline.reduce((n, p) => n + p.cases.length, 0);
  const cost = headline.reduce((s, p) => s + p.cases.reduce((t, c) => t + Number(c.cost_usd), 0), 0);
  const bugs = tallyBugs(headline).length;
  const judged = headline.flatMap((p) => (p.agreement?.overall ? [p.agreement.overall] : []));
  const agreed = judged.reduce((n, a) => n + a.agreed, 0);
  const labelled = judged.reduce((n, a) => n + a.total, 0);
  const stats = [
    [`$${cost.toFixed(2)}`, `agent cost for all ${runs} runs`],
    [`$${(cost / runs).toFixed(3)}`, "average cost of one run"],
    [`${agreed} of ${labelled}`, "judge verdicts matched the author's blind labels"],
  ];

  return (
    <>
      <section aria-labelledby="hero-heading" className={`${container} animate-enter pb-16 pt-24 text-center md:pb-20 md:pt-32`}>
        <h1 id="hero-heading" className="mx-auto max-w-4xl text-4xl leading-[1.05] sm:text-5xl tracking-[-0.02em] md:text-7xl">
          <span className="block md:inline">{bugs} planted bugs.</span>{" "}
          <span className="block md:inline">{runs} runs.</span>{" "}
          <span className="block">Every miss published.</span>
        </h1>
        <p className="mx-auto mt-6 max-w-xl text-lg">
          Sundew is a browser agent that tests web apps the way a person would. This is how three versions of it
          scored on bugs they were never built against.
        </p>
        <div className="mt-10 flex flex-wrap justify-center gap-3">
          <Link href="#results" className={`${pill} bg-heading text-bg hover:opacity-88`}>See the results</Link>
          <Link href="/case-study" className={`${pill} border border-border-strong bg-surface-3 text-heading`}>Read the case study</Link>
        </div>
      </section>

      <div className={`${container} grid gap-4`}>
        <section aria-labelledby="demo-heading" className={tile}>
          <h2 id="demo-heading" className="text-xl">Watch it catch a bug</h2>
          <p className="mb-6 mt-1 max-w-2xl text-muted">
            Real runs from the benchmark. The agent follows a user flow, checks each step, and reports what looks
            wrong.
          </p>
          <DemoReel runs={demoRuns} />
        </section>
        <section aria-labelledby="heatmap-heading" className={tile}>
          <div className="mb-6 flex flex-wrap items-baseline justify-between gap-x-6">
            <div>
              <h2 id="heatmap-heading" className="text-xl">Which bugs each version caught</h2>
              <p className="mt-1 max-w-2xl text-muted">
                Each square is one planted bug. Brighter means more of its three runs caught it.
              </p>
            </div>
            <Link href="/case-study#misses" className="text-sm text-heading underline-offset-4 hover:underline">See the misses</Link>
          </div>
          <BugHeatmap passes={headline} />
        </section>
      </div>

      <section aria-label="Totals" className={`${container} pt-24 md:pt-28`}>
        <dl className="grid border-y border-border md:grid-cols-3">
          {stats.map(([value, label], i) => (
            <div key={label} className={`flex flex-col-reverse justify-end py-10 md:px-10 ${i > 0 ? "border-t border-border md:border-l md:border-t-0" : "md:pl-0"}`}>
              <dt className="mt-3 text-muted">{label}</dt>
              <dd className="text-5xl tabular-nums tracking-[-0.02em] text-heading md:text-6xl">{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section id="results" aria-labelledby="results-heading" className={`${container} pt-24 md:pt-28`}>
        <h2 id="results-heading" className="text-4xl tracking-[-0.02em] md:text-5xl">Results</h2>
        <p className="mt-4 max-w-2xl text-lg">
          Each version ran three times on the test split of each app. The dashboard is held out: no version was built
          against it. The playwright-mcp-haiku row is plain Claude Code with Playwright MCP on the same model, cases,
          judge and scoring. Five of its eight false alarms on Conduit report a real inconsistency in the app's date
          formats that is not on the list of existing bugs.
        </p>
        <div className="mt-10">
          <HeadlineTable passes={headline} baseline={baseline} />
        </div>
      </section>

      <section id="passes" aria-labelledby="passes-heading" className={`${container} pt-24 md:pt-28`}>
        <h2 id="passes-heading" className="text-4xl tracking-[-0.02em] md:text-5xl">Every pass</h2>
        <p className="mb-10 mt-4 max-w-2xl text-lg">Per-run verdicts, costs and replays.</p>
        <Group title={`Test split (${headline.length})`}>
          {headline.map((p) => (
            <PassCases key={p.id} pass={p} badges={[]} />
          ))}
        </Group>
        <Group title={`Seen during development (${dev.length})`}>
          <p className="max-w-3xl">
            These runs were used to build the agents, so they are not a fair measure. v3-haiku failed its freeze rule
            on false alarms, and v2-haiku stayed the frozen agent.
          </p>
          {dev.map((p) => (
            <PassCases key={p.id} pass={p} badges={[]} />
          ))}
        </Group>
        <Group title={`Ran on AWS (${aws.length})`}>
          {aws.map((p) => (
            <PassCases key={p.id} pass={p} badges={[`${p.header.split} split`]} />
          ))}
        </Group>
        {replays.length > 0 ? (
          <Group title={`Replays (${replays.length})`}>
            <p className="max-w-3xl">Runs recorded to show the replay. Their scores are not published.</p>
            <ReplayList passes={replays} />
          </Group>
        ) : null}
        <div className="border-t border-border" />
      </section>

      <footer className={`${container} pb-12 pt-24 text-xs text-muted md:pt-28`}>
        <p>Every figure comes from the exported results in the open-source repo&apos;s <code>results/</code> folder.</p>
      </footer>
    </>
  );
}
