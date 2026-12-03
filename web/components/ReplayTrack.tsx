import type { RunFinding, RunStep } from "../types/export.ts";
import type { Marker } from "../utils/timeline.ts";

interface ReplayTrackProps {
  steps: RunStep[];
  findings: RunFinding[];
  markers: Marker[];
  lengthMs: number;
  ms: number;
  currentIdx: number;
  onScrub: (ms: number) => void;
  onJump: (stepIdx: number) => void;
}

const MARKER_OFFSET_PX = 24;

function pixelColor(pct: number): string {
  if (pct < 34) return "bg-grad-1";
  return pct < 67 ? "bg-grad-2" : "bg-grad-3";
}

export function ReplayTrack({ steps, findings, markers, lengthMs, ms, currentIdx, onScrub, onJump }: ReplayTrackProps) {
  const seen = new Map<number, number>();
  return (
    <div className="relative flex-1 pt-7">
      <div className="absolute inset-x-0 top-0 h-6">
        {markers.map((m) => {
          const n = seen.get(m.stepIdx) ?? 0;
          seen.set(m.stepIdx, n + 1);
          const finding = findings.find((f) => f.idx === m.findingIdx);
          const label = `Finding ${m.findingIdx + 1}: ${finding?.title ?? ""}`;
          const isActive = m.stepIdx === currentIdx;
          return (
            <button
              key={m.findingIdx}
              type="button"
              aria-label={label}
              title={label}
              onClick={() => onJump(m.stepIdx)}
              style={{ left: `${m.pct}%`, marginLeft: n * MARKER_OFFSET_PX }}
              className={`absolute flex min-h-6 min-w-6 -translate-x-1/2 cursor-pointer flex-col items-center gap-0.5 rounded-control px-1 text-[10px] font-medium transition-colors hover:text-heading ${isActive ? "text-heading" : "text-muted"}`}
            >
              <span aria-hidden="true" className={`size-2.5 ${pixelColor(m.pct)}`} />
              <span aria-hidden="true">{m.findingIdx + 1}</span>
            </button>
          );
        })}
      </div>
      <label htmlFor="replay-scrub" className="sr-only">Timeline position</label>
      <input
        id="replay-scrub"
        type="range"
        min={0}
        max={lengthMs}
        step={1}
        value={ms}
        aria-valuetext={`Step ${currentIdx + 1} of ${steps.length}, ${(ms / 1000).toFixed(1)} s`}
        onChange={(e) => onScrub(Number(e.target.value))}
        className="replay-range w-full"
      />
    </div>
  );
}
