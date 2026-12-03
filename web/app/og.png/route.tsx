import { ImageResponse } from "next/og";
import { BRAND } from "../../utils/brandColors.ts";
import { groupPasses, headlineCounts } from "../../utils/groupPasses.ts";
import { loadPasses, loadReplayOnlyIds } from "../../utils/loadData.ts";

const size = { width: 1200, height: 630 };
export const dynamic = "force-static";

export function GET() {
  const { runs, bugs } = headlineCounts(groupPasses(loadPasses(), loadReplayOnlyIds()).headline);
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between", padding: 80, background: BRAND.bg, color: BRAND.heading }}>
        <div style={{ display: "flex", alignItems: "center", gap: 16, fontSize: 36 }}>
          <div style={{ width: 28, height: 28, borderRadius: 9999, background: BRAND.dot }} />
          Sundew
        </div>
        <div style={{ display: "flex", flexDirection: "column", fontSize: 80, lineHeight: 1.05, letterSpacing: -2 }}>
          <span>{`${bugs} planted bugs. ${runs} runs.`}</span>
          <span>Every miss published.</span>
        </div>
        <div style={{ fontSize: 30, color: BRAND.muted }}>
          A browser QA agent and the open benchmark that scores it.
        </div>
      </div>
    ),
    size,
  );
}
