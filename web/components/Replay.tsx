"use client";

import { useEffect, useState } from "react";
import type { KeyboardEvent } from "react";
import type { RunFinding, RunStep } from "../types/export.ts";
import { describeAction } from "../utils/textLines.ts";
import { frameFor, markers, runLengthMs, stepAt } from "../utils/timeline.ts";
import { ReplayTrack } from "./ReplayTrack.tsx";
import { StepPanel } from "./StepPanel.tsx";

const PLAY_INTERVAL_MS = 700;
const btn =
  "cursor-pointer rounded-pill border border-border-strong bg-surface-3 px-4 py-2.5 text-sm font-medium leading-none text-body transition-colors hover:text-heading disabled:cursor-default disabled:text-faint";

// Steps load from a static file so the page doesn't embed them (Next writes page data several times over).
export function Replay({ runId, findings }: { runId: string; findings: RunFinding[] }) {
  const [steps, setSteps] = useState<RunStep[] | null>(null);
  const [hasFailed, setHasFailed] = useState(false);

  useEffect(() => {
    let isCurrent = true;
    fetch(`/runs/${runId}/steps.json`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((s: RunStep[]) => isCurrent && setSteps(s))
      .catch(() => isCurrent && setHasFailed(true));
    return () => {
      isCurrent = false;
    };
  }, [runId]);

  if (hasFailed) return <p role="alert">The replay could not be loaded.</p>;
  if (!steps) {
    return (
      <p role="status" className="grid aspect-[1280/800] place-items-center rounded-window border border-border-strong bg-surface-2 text-muted">
        Loading replay…
      </p>
    );
  }
  return <Player steps={steps} findings={findings} />;
}

function Player({ steps, findings }: { steps: RunStep[]; findings: RunFinding[] }) {
  const lengthMs = runLengthMs(steps);
  const [ms, setMs] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const idx = stepAt(steps, ms);
  const last = steps.length - 1;
  const step = steps[idx];

  useEffect(() => {
    if (!isPlaying) return;
    const timer = setInterval(() => {
      setMs((current) => {
        const next = stepAt(steps, current) + 1;
        if (next > last) {
          setIsPlaying(false);
          return current;
        }
        return steps[next].started_ms;
      });
    }, PLAY_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [isPlaying, steps, last]);

  if (!step) return <p>This run recorded no steps.</p>;

  const goTo = (target: number) => setMs(steps[Math.max(0, Math.min(last, target))].started_ms);
  const handleKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    const target = e.target as HTMLElement;
    if (target instanceof HTMLInputElement) return;
    if (e.key === "ArrowRight") goTo(idx + 1);
    else if (e.key === "ArrowLeft") goTo(idx - 1);
    else if (e.key === " " && !(target instanceof HTMLButtonElement) && target.tagName !== "SUMMARY") setIsPlaying((p) => !p);
    else return;
    e.preventDefault();
  };
  const shot = frameFor(steps, idx);
  const atStep = findings.filter((f) => f.step_idx === idx);

  return (
    <section
      aria-label="Timeline replay"
      onKeyDown={handleKeyDown}
      className="overflow-hidden rounded-window border border-border-strong bg-surface-2 shadow-2xl"
    >
      <div className="grid md:grid-cols-[2fr_1fr]">
        <div
          tabIndex={0}
          role="group"
          aria-label="Replay screen. Space plays or pauses. Left and right arrows step."
          className="relative aspect-[1280/800] bg-surface-1 md:border-r md:border-border"
        >
          {shot ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={`/shots/${shot}`}
              alt={`Step ${idx + 1} of ${steps.length}: ${describeAction(step.action)}`}
              className="size-full object-contain"
            />
          ) : (
            <p className="grid size-full place-items-center text-muted">No screenshot for this step.</p>
          )}
          {atStep.length > 0 ? (
            <p className="absolute right-2.5 top-2.5 flex items-center gap-1.5 rounded-pill bg-bg/90 px-2.5 py-1.5 text-xs font-medium text-heading">
              <span aria-hidden="true" className="size-2.5 bg-grad-2" />
              {atStep.length === 1 ? "Finding reported here" : `${atStep.length} findings reported here`}
            </p>
          ) : null}
        </div>
        <div className="max-h-[32rem] overflow-y-auto md:h-0 md:max-h-none md:min-h-full">
          <StepPanel step={step} total={steps.length} findings={atStep} isPlaying={isPlaying} />
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3 border-t border-border bg-surface-1 px-4 pb-4 pt-3">
        <div className="flex gap-2">
          <button type="button" className={btn} onClick={() => goTo(idx - 1)} disabled={idx === 0}>Prev</button>
          <button
            type="button"
            className={`${btn} min-w-21 border-heading bg-heading text-bg hover:text-bg hover:opacity-90`}
            onClick={() => {
              if (!isPlaying && idx === last) setMs(0);
              setIsPlaying((p) => !p);
            }}
          >
            {isPlaying ? "Pause" : "Play"}
          </button>
          <button type="button" className={btn} onClick={() => goTo(idx + 1)} disabled={idx === last}>Next</button>
        </div>
        <div className="min-w-48 flex-1">
          <ReplayTrack
            steps={steps}
            findings={findings}
            markers={markers(steps, findings)}
            lengthMs={lengthMs}
            ms={ms}
            currentIdx={idx}
            onScrub={setMs}
            onJump={goTo}
          />
        </div>
        <span className="whitespace-nowrap text-xs tabular-nums text-muted">
          {(ms / 1000).toFixed(1)} / {(lengthMs / 1000).toFixed(1)} s
        </span>
      </div>
    </section>
  );
}
