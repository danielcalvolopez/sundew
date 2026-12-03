"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { cameraView, SHOT_ASPECT } from "../utils/demoReel.ts";
import type { Box, DemoRun, Point } from "../utils/demoReel.ts";

const BEAT_MS = 2200;
const REVEAL_MS = 1800;
const CARD_MS = 6000;
const NARROW_ASPECT = 1;

const control = "cursor-pointer rounded-pill px-3 py-1.5 text-sm transition-colors duration-150 hover:text-heading";

const pct = (b: Box): CSSProperties => ({ left: `${b.left}%`, top: `${b.top}%`, width: `${b.width}%`, height: `${b.height}%` });

interface FrameProps {
  shot: string;
  at: Point;
  zoom: number;
  aspect: number;
  alt: string;
  ring?: Box;
  cursor?: Point;
  isCovered?: boolean;
  className?: string;
  children?: ReactNode;
}

function Frame({ shot, at, zoom, aspect, alt, ring, cursor, isCovered = false, className = "", children }: FrameProps) {
  const [shots, setShots] = useState({ cur: shot, prev: shot });
  if (shots.cur !== shot) setShots({ cur: shot, prev: shots.cur });
  const v = cameraView(at, zoom, aspect);
  const glide = "transition-all duration-1200 ease-in-out";
  return (
    <div className={`relative overflow-hidden bg-surface-1 ${className}`} style={{ aspectRatio: aspect }}>
      <div
        className={`absolute left-0 top-0 aspect-1280/800 w-full ${isCovered ? "opacity-0" : ""}`}
        style={{
          transform: `translate(${v.tx}%, ${v.ty}%) scale(${zoom})`,
          transformOrigin: "0 0",
          transition: "transform 1200ms var(--ease-in-out), opacity 450ms var(--ease-out)",
        }}
      >
        {shots.prev !== shot ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={`/shots/${shots.prev}`} alt="" className="absolute inset-0 size-full" />
        ) : null}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img key={shot} src={`/shots/${shot}`} alt={alt} className="relative size-full animate-fade" />
      </div>
      {ring ? (
        <span aria-hidden="true" className={`absolute rounded-control border-2 border-grad-1 ring-4 ring-grad-2/30 ${glide}`} style={pct(v.box(ring))} />
      ) : null}
      {cursor ? (
        <svg
          aria-hidden="true"
          viewBox="0 0 24 24"
          className={`absolute size-6 fill-bg stroke-heading stroke-[1.5] drop-shadow-lg ${glide}`}
          style={{ left: `${v.point(cursor)[0]}%`, top: `${v.point(cursor)[1]}%` }}
        >
          <path d="M5 3l14 8-6 2-2 6z" />
        </svg>
      ) : null}
      {children}
    </div>
  );
}

function useFrameAspect(): number {
  const [aspect, setAspect] = useState(SHOT_ASPECT);
  useEffect(() => {
    const query = window.matchMedia("(max-width: 767px)");
    const update = () => setAspect(query.matches ? NARROW_ASPECT : SHOT_ASPECT);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return aspect;
}

function Verdict({ run }: { run: DemoRun }) {
  const last = run.beats.at(-1);
  if (!last) return null;
  const centre: Point = [run.box.left + run.box.width / 2, run.box.top + run.box.height / 2];
  const value = "mt-1 truncate text-3xl tracking-[-0.03em] sm:text-4xl md:text-7xl";
  const crop = "mt-3 rounded-inner border border-border md:mt-6";
  return (
    <div className="absolute inset-0 grid animate-fade content-center gap-4 p-5 [animation-delay:450ms] sm:gap-6 md:gap-10 md:p-12">
      <p className="text-sm text-muted md:text-base">{run.field}</p>
      <div className="grid grid-cols-2 gap-4 sm:gap-6 md:gap-10">
        <figure className="min-w-0">
          <figcaption className="text-sm text-muted">Expected</figcaption>
          <p className={`${value} text-heading`}>{run.expected.value}</p>
          <Frame shot={run.expected.shot} at={run.expected.at} zoom={3.2} aspect={3} alt="The page before the bug" className={crop} />
        </figure>
        <figure className="min-w-0">
          <figcaption className="text-sm text-muted">Got</figcaption>
          <p className={`${value} text-grad-2`}>{run.got}</p>
          <Frame shot={last.shot} at={centre} zoom={3.2} aspect={3} alt="The page showing the bug" ring={run.box} className={crop} />
        </figure>
      </div>
      <p className="line-clamp-2 max-w-2xl text-sm leading-snug text-muted">
        Sundew reported: <span className="text-body">{run.title}</span>
      </p>
    </div>
  );
}

export function DemoReel({ runs }: { runs: DemoRun[] }) {
  const [runIdx, setRunIdx] = useState(0);
  const [step, setStep] = useState(0);
  const [isCardShown, setIsCardShown] = useState(false);
  const [isPlaying, setIsPlaying] = useState(true);
  const [isVisible, setIsVisible] = useState(true);
  const rootRef = useRef<HTMLDivElement>(null);
  const aspect = useFrameAspect();

  const run = runs[runIdx];
  const isCaught = step === run.beats.length - 1;
  const beat = run.beats[step];

  function pick(i: number) {
    setRunIdx(i);
    setStep(0);
    setIsCardShown(false);
  }

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setIsPlaying(false);
      setStep(runs[0].beats.length - 1);
      setIsCardShown(true);
    }
    const node = rootRef.current;
    if (!node) return;
    const observer = new IntersectionObserver(([entry]) => setIsVisible(entry.isIntersecting));
    observer.observe(node);
    return () => observer.disconnect();
  }, [runs]);

  useEffect(() => {
    if (!isPlaying || !isVisible) return;
    const [next, ms]: [() => void, number] = !isCaught
      ? [() => setStep(step + 1), BEAT_MS]
      : !isCardShown
        ? [() => setIsCardShown(true), REVEAL_MS]
        : [() => pick((runIdx + 1) % runs.length), CARD_MS];
    const timer = setTimeout(next, ms);
    return () => clearTimeout(timer);
  }, [isPlaying, isVisible, isCaught, isCardShown, step, runIdx, runs.length]);

  return (
    <div ref={rootRef}>
      <Frame
        shot={beat.shot}
        at={beat.at}
        zoom={isCaught ? 2 : Math.min(beat.zoom, 1.6)}
        aspect={aspect}
        alt={beat.caption}
        ring={isCaught && !isCardShown ? run.box : undefined}
        cursor={isCaught ? undefined : beat.at}
        isCovered={isCardShown}
        className="rounded-window border border-border-strong"
      >
        {isCardShown ? (
          <Verdict run={run} />
        ) : (
          <p
            key={`${run.id}-${step}`}
            className="absolute left-4 top-4 flex animate-enter items-center gap-2 rounded-inner bg-bg/85 px-3 py-1.5 text-sm text-heading backdrop-blur md:left-5 md:top-5"
          >
            {isCaught ? <span aria-hidden="true" className="size-2 bg-grad-1" /> : <span className="tabular-nums text-muted">{step + 1}</span>}
            {beat.caption}
          </p>
        )}
      </Frame>

      <div hidden>
        {[...new Set([...run.beats.map((b) => b.shot), run.expected.shot])].map((shot) => (
          // eslint-disable-next-line @next/next/no-img-element
          <img key={shot} src={`/shots/${shot}`} alt="" />
        ))}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-1 text-muted">
        {runs.map((r, i) => (
          <button
            key={r.id}
            type="button"
            aria-pressed={i === runIdx}
            onClick={() => pick(i)}
            className={`${control} ${i === runIdx ? "bg-badge text-heading" : ""}`}
          >
            {r.app}
          </button>
        ))}
        <button type="button" onClick={() => setIsPlaying(!isPlaying)} className={`${control} ml-auto`}>
          {isPlaying ? "Pause" : "Play"}
        </button>
        <Link href={`/runs/${run.id}`} className={`${control} text-heading no-underline`}>
          Open this run
        </Link>
      </div>
    </div>
  );
}
