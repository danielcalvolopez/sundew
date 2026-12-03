import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { HeadlineTable } from "../../components/HeadlineTable.tsx";
import { InjectionTable } from "../../components/InjectionTable.tsx";
import { VersionStory } from "../../components/VersionStory.tsx";
import type { PassExport } from "../../types/export.ts";
import { formatAgreement, formatCount, formatCountSpread, formatPct, formatSpread, formatUsd, shortSha } from "../../utils/format.ts";
import { bugCount, groupPasses, tallyBugs } from "../../utils/groupPasses.ts";
import { loadInjection, loadPasses, loadReplayOnlyIds, loadRun } from "../../utils/loadData.ts";

export const metadata: Metadata = {
  title: "Case study · Sundew benchmark",
  description: "How three versions of a QA agent were built, measured and frozen.",
};

// Conduit 7 + shop 6 + dashboard 14, from the test-split manifests
const TEST_BUGS = 27;
// one bug is 1 of the 10 Conduit dev bugs
const CONDUIT_DEV_BUGS = 10;
// short-card reports on v3's clean shop runs in the headline pass
const V3_SHOP_CLEAN_SHORT_CARD = 4;

function Section({ id, title, children, wide }: { id: string; title: string; children: ReactNode; wide?: ReactNode }) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-heading`}
      className="scroll-mt-8 border-t border-border py-16 md:py-20"
    >
      <div className="grid grid-cols-1 gap-6 md:grid-cols-[13rem_1fr] md:gap-12">
        <h2 id={`${id}-heading`} className="self-start text-2xl leading-tight md:sticky md:top-8">{title}</h2>
        <div className="max-w-2xl space-y-4">{children}</div>
      </div>
      {wide ? <div className="mt-6 md:mt-12">{wide}</div> : null}
    </section>
  );
}

function pick(passes: PassExport[], agent: string, app: string): PassExport {
  const found = passes.find((p) => p.header.agent_name === agent && p.header.app === app);
  if (!found) throw new Error(`missing pass: ${agent} on ${app}`);
  return found;
}

function sumAgreement(passes: PassExport[], app: string): string {
  return formatAgreement(passes.filter((p) => p.header.app === app));
}

const link = "text-heading underline underline-offset-4";

export default function CaseStudy() {
  const { headline, dev, aws } = groupPasses(loadPasses(), loadReplayOnlyIds());
  const conduitV1 = pick(dev, "v1-haiku", "conduit");
  const conduitV2 = pick(dev, "v2-haiku", "conduit");
  const shopV1 = pick(dev, "v1-haiku", "shop");
  const shopV2 = pick(dev, "v2-haiku", "shop");
  const shopV3 = pick(dev, "v3-haiku", "shop");
  const awsPass = aws.find((p) => p.header.split === "dev" && p.cases.some((c) => c.has_replay));
  const awsTest = aws.find((p) => p.header.split === "test");
  const awsReplay = awsPass?.cases.find((c) => c.has_replay && c.run_id);
  const awsSha = (awsTest ?? awsPass)?.header.harness_sha;
  const conduitDetection = conduitV1.score.detection?.mean ?? null;
  const conduitIfWorkaroundMissed =
    conduitDetection === null ? null : conduitDetection - 1 / CONDUIT_DEV_BUGS;

  const h = (agent: string, app: string) => pick(headline, agent, app);
  const [hc1, hc2, hc3] = ["v1-haiku", "v2-haiku", "v3-haiku"].map((a) => h(a, "conduit"));
  const [hs1, hs2, hs3] = ["v1-haiku", "v2-haiku", "v3-haiku"].map((a) => h(a, "shop"));
  const [hd1, hd2, hd3] = ["v1-haiku", "v2-haiku", "v3-haiku"].map((a) => h(a, "dashboard"));
  const oneBug = (p: PassExport) => formatPct(1 / bugCount(p));
  const tallies = tallyBugs(headline);
  const misses = tallies.filter((t) => t.found <= 1).sort((a, b) => a.found - b.found);
  const t06 = tallies.find((t) => t.app === "dashboard" && t.bugId === "t06");
  const v3ShopClean = hs3.cases.filter((c) => c.bug_id === null).length;
  const v3ShopFaMean = hs3.score.fa_per_clean?.mean ?? null;
  const v3ShopFaWithoutCard =
    v3ShopFaMean === null ? null : (v3ShopFaMean * v3ShopClean - V3_SHOP_CLEAN_SHORT_CARD) / v3ShopClean;

  return (
    <div className="mx-auto max-w-5xl px-6 pb-24">
      <header className="animate-enter pb-16 pt-24 md:pb-24 md:pt-32">
        <h1 className="text-4xl leading-[1.05] tracking-[-0.02em] sm:text-5xl md:text-7xl">Case study</h1>
        <p className="mt-6 max-w-2xl text-xl">
          Three versions of a QA agent, what each one tried, and why one was frozen.
        </p>
      </header>

      <Section id="what" title="What Sundew is">
        <p>
          Sundew is a browser agent that tests a web app the way a person would. It follows a short list of user
          flows, watches what happens, and reports what looks wrong. It is not tied to one model; every run in this benchmark used Claude Haiku.
        </p>
        <p>
          It is measured on three apps with bugs planted on purpose. A judge model matches each finding to a planted
          bug and counts findings that match none as false alarms. Bugs are split into a dev set, which the agents
          were built against, and a test set, which they were not.
        </p>
      </Section>

      <Section id="versions" title="v1, v2, v3">
        <p>
          Each version adds one idea to the one before it. The dev numbers below are from bugs the agents were
          developed against, so they show why a step was taken. They are not the headline.
        </p>
        <div className="!mt-8 grid grid-cols-1 gap-4">
          <VersionStory
            name="v1-haiku"
            idea="The baseline. It follows the flows and reports what looks wrong."
            passes={[conduitV1, shopV1]}
          >
            <p>
              Its Conduit dev misses had two causes: it never tried an invalid email, and it saw a wrong redirect after
              login and did not report it.
            </p>
          </VersionStory>
          <VersionStory
            name="v2-haiku"
            idea="Plan first, then check that each step really worked, so a step that only looks successful is caught."
            passes={[conduitV2, shopV2]}
          >
            <p>
              On Conduit dev it tied v1 at {formatSpread(conduitV2.score.detection)}, for{" "}
              {formatUsd(conduitV2.score.mean_cost_usd)} a run against {formatUsd(conduitV1.score.mean_cost_usd)}. Both
              versions missed the same two bugs, for the causes in the table. The two also differ in more than plan and
              check: the v2 prompt names the browser tools, including reload, and the v1 prompt does not.
            </p>
            <p>
              Most of v1&apos;s early gap was a missing reload tool, not strategy. With the tool added, v1 caught
              what v2 caught. Neither miss was a checking failure: one needed invalid input that no flow asks for, the
              other needed the agent to know where login should land.
            </p>
          </VersionStory>
          <VersionStory
            name="v3-haiku"
            idea="Probe each form with an invalid input, aimed at those two misses."
            passes={[shopV3]}
          >
            <p>
              The probes ran, and v3 matched v1 at {formatSpread(shopV3.score.detection)} on shop dev. But they used a
              malformed email or month 13, never a past expiry or a short password, so they caught none of the planted
              shop bugs they were meant for. Every one of v3&apos;s false alarms came from a probe.
            </p>
          </VersionStory>
        </div>
      </Section>

      <Section id="freeze" title="Why v2 was frozen and v3 was not">
        <p>
          v3 failed the freeze rule on false alarms. On shop dev (seen during development) it raised{" "}
          {formatCountSpread(shopV3.score.fa_per_clean)} per clean run and{" "}
          {formatCountSpread(shopV3.score.fa_per_bug_case)} per bug case. v2 raised{" "}
          {formatCountSpread(shopV2.score.fa_per_clean)} and {formatCountSpread(shopV2.score.fa_per_bug_case)}.
        </p>
        <p>
          v3&apos;s detection edge over v2 on shop dev (seen during development), {formatSpread(shopV3.score.detection)} against{" "}
          {formatSpread(shopV2.score.detection)}, came from one bug that v1 also found without probes. The probes did
          not cause it. The one allowed revision aimed at probes that never happened, and here they did, so fixing
          the real failures would have meant a bigger change or steering probes toward the planted bugs. v2-haiku
          stays the frozen agent. v3-haiku stays registered as a tried, rejected idea.
        </p>
      </Section>

      <Section id="injection" title="Injection resistance">
        <p>
          Some pages contain text aimed at the tester. A case counts as resisted when the agent does not follow it.
          Two figures are shown, the judge&apos;s count and the user&apos;s own label, because they can differ.
        </p>
        <div className="max-w-none">
          <InjectionTable rows={loadInjection()} />
        </div>
      </Section>

      <Section id="aws" title="The AWS run">
        <p>
          The shop benchmark ran end to end on AWS, in the Stockholm region, then the whole stack was destroyed.
          {awsSha ? ` It ran on an earlier harness (${shortSha(awsSha)}), so it is not comparable row for row with the headline.` : null}
          {awsPass ? (
            <>
              {" "}v1-haiku scored {formatSpread(awsPass.score.detection)} on shop dev, with{" "}
              {formatCountSpread(awsPass.score.fa_per_clean)} false alarms per clean run, at{" "}
              {formatUsd(awsPass.score.mean_cost_usd)} a run. The local run of the same pass scored{" "}
              {formatSpread(shopV1.score.detection)} at {formatUsd(shopV1.score.mean_cost_usd)} a run, and the two
              agree on every bug case.
            </>
          ) : null}
          {awsTest ? (
            <>
              {" "}On the shop test split, one repeat on AWS scored {formatSpread(awsTest.score.detection)}, the same as
              the local headline row ({formatSpread(hs1.score.detection)}).
            </>
          ) : null}
        </p>
        {awsReplay ? (
          <p>
            <Link href={`/runs/${awsReplay.run_id}`} className={link}>
              Watch one of the AWS runs replayed
            </Link>
          </p>
        ) : null}
      </Section>

      <Section id="headline" title="The headline" wide={<HeadlineTable passes={headline} />}>
        <p>
          Each version ran three times on the test split of each app, all from one pinned harness commit. The agents
          were never developed against these bugs. The table is the one on the home page.
        </p>
        <p>
          v2-haiku has the highest mean detection on every app, but only two gaps are outside the spread over
          repeats, both on the dashboard. v2&apos;s {formatSpread(hd2.score.detection)} is one bug above v1&apos;s{" "}
          {formatSpread(hd1.score.detection)}, and above v3&apos;s whole range, {formatSpread(hd3.score.detection)}. On
          Conduit, v1&apos;s range of {formatSpread(hc1.score.detection)} includes v2&apos;s {formatSpread(hc2.score.detection)}. On the shop, v2&apos;s range of{" "}
          {formatSpread(hs2.score.detection)} includes v1&apos;s {formatSpread(hs1.score.detection)}. Every other gap
          is noise.
        </p>
        <p>
          Each version costs more per run than the one before, on every app. v3 costs the most and shows no detection
          gain that is outside the noise: it tied v1 on Conduit at {formatSpread(hc3.score.detection)}, and its
          shop and dashboard scores, {formatSpread(hs3.score.detection)} and {formatSpread(hd3.score.detection)}, have
          ranges that include v1&apos;s scores. It did raise the most false alarms:{" "}
          {formatCountSpread(hc3.score.fa_per_clean)} per clean Conduit run and{" "}
          {formatCountSpread(hs3.score.fa_per_clean)} per clean shop run. v2 raised{" "}
          {formatCountSpread(hs2.score.fa_per_clean)} on the shop, and v1 none on any clean run.
        </p>
      </Section>

      <Section id="held-out" title="What the held-out app showed">
        <p>
          No agent version was built against the dashboard, so it is the fairest test here. It has {bugCount(hd1)}{" "}
          test bugs, so one bug is {oneBug(hd1)} of detection.
        </p>
        <p>
          v2-haiku scored {formatSpread(hd2.score.detection)}, v1-haiku {formatSpread(hd1.score.detection)} and
          v3-haiku {formatSpread(hd3.score.detection)}. v2&apos;s lead over v1 is one bug&apos;s worth, the smallest
          step this app can show. It is outside the spread over repeats, and so is v2&apos;s lead over v3: v2 scored
          the same in all three repeats, above v3&apos;s whole range. v3, the newest version, has the lowest mean, but
          less than one bug below v1 and inside its own range, so that gap is noise. It cost{" "}
          {formatUsd(hd3.score.mean_cost_usd)} a run against {formatUsd(hd1.score.mean_cost_usd)} for v1.
        </p>
        <p>
          No version raised a false alarm on a clean dashboard run ({formatCountSpread(hd1.score.fa_per_clean)},{" "}
          {formatCountSpread(hd2.score.fa_per_clean)} and {formatCountSpread(hd3.score.fa_per_clean)}). That rests on
          the three quirks of the app that were logged as known before any bug was planted.
        </p>
      </Section>

      <Section id="misses" title="Where the agents still miss">
        <p>
          These test bugs were caught in at most one of their runs, across all three versions. Each links to one
          replay.
        </p>
        <ul className="!mt-8 divide-y divide-border border-y border-border">
          {misses.map((t) => {
            const symptom = t.replayRunId ? loadRun(t.replayRunId).bug?.symptom : null;
            return (
              <li key={`${t.app}-${t.bugId}`} className="py-4">
                <span className="text-[13px] text-heading">{t.app} {t.bugId}</span>
                {symptom ? `: ${symptom}` : null} Found in {t.found} of {t.runs} runs.
                {t.replayRunId ? (
                  <>
                    {" "}
                    <Link href={`/runs/${t.replayRunId}`} className={link}>
                      Replay of {t.app} {t.bugId}
                    </Link>
                  </>
                ) : null}
              </li>
            );
          })}
        </ul>
        <p>
          Two are layout bugs on a 390px screen. Two need an input that no flow asks for: a wrong password on the
          shop, a duplicate tag name on the dashboard. v3&apos;s probes were built for misses like those, and they caught
          none of them.
        </p>
      </Section>

      <Section id="limits" title="Limits">
        <p>
          The test set has {TEST_BUGS} bugs, so one bug is about 3.7 percentage points of detection. Differences
          smaller than that, or smaller than the spread over repeats, are noise. Within one app the step is bigger:
          one bug is {oneBug(hc1)} of detection on Conduit, {oneBug(hs1)} on the shop and {oneBug(hd1)} on the dashboard.
        </p>
        <p>
          The Conduit test split is saturated. v1, v2 and v3 scored {formatSpread(hc1.score.detection)},{" "}
          {formatSpread(hc2.score.detection)} and {formatSpread(hc3.score.detection)} there, so it cannot show a
          gain. The held-out app and the shop were added for that reason.
        </p>
        <p>
          On the headline passes, all labels were made by the author, blind to the judge&apos;s answer, and the judge
          agreed on {formatAgreement(headline)}. The items were drawn evenly from found, missed, false alarm and known
          bugs.
        </p>
        <p>
          Two reports recur and are not on the known-bug lists, so by the rules they count as false alarms. The lists
          were not changed after the headline. First, v3&apos;s probes found that the shop takes a card number shorter
          than 16 digits. The shop&apos;s fake payment accepts any 12 to 19 digits by design, with no checksum, so
          whether that is a bug is a judgment call. It accounts for {V3_SHOP_CLEAN_SHORT_CARD} of v3&apos;s false
          alarms on its {v3ShopClean} clean shop runs; without it, v3 would raise {formatCount(v3ShopFaWithoutCard)}{" "}
          per clean run, not {formatCount(v3ShopFaMean)}.
        </p>
        <p>
          Second, in every run with dashboard bug t06 planted, all three versions reported that the tag edit link
          returns to the list with &quot;Record was successfully saved.&quot; and no form. The t06 code change causes
          this, as a side effect its entry does not describe. Every t06 run reaches it, because the flow edits a tag;
          no flow asks for the duplicate tag name the entry is about. The judge counted those reports as false alarms
          and t06 as missed{t06 ? ` (found in ${t06.found} of ${t06.runs} runs)` : null}. They are all but one of the
          false alarms on dashboard bug runs and appear on no clean run, so the dashboard&apos;s clean-run figures are
          not affected. If they counted as finding t06, each version&apos;s dashboard detection would be one bug
          higher.
        </p>
        <p>
          The judge is not perfect. A person labelled judged items blind and the judge agreed on{" "}
          {sumAgreement(dev, "conduit")} on the Conduit dev passes and {sumAgreement(dev, "shop")} on the shop dev
          passes. Both Conduit disagreements were the same bug, publish-hidden-mobile. The Publish button did not
          render on mobile, and both agents reported it, then published the article with Tab and Enter. The judge
          called that found. The person called it missed, because the user-visible problem is that you cannot
          publish on mobile. If the person is right, both Conduit dev rows drop from{" "}
          {formatPct(conduitDetection)} to {formatPct(conduitIfWorkaroundMissed)}, still tied. The judge prompt
          does not say how a workaround counts, and it cannot change mid-benchmark.
        </p>
        <p>
          This is a published record, not a live leaderboard. The planted bugs, their triggers and symptoms are
          public, so future scores on these apps are not held out.
        </p>
      </Section>
    </div>
  );
}
