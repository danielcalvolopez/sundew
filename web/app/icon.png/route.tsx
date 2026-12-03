import { ImageResponse } from "next/og";
import { BRAND } from "../../utils/brandColors.ts";

const size = { width: 32, height: 32 };
export const dynamic = "force-static";

export function GET() {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", alignItems: "center", justifyContent: "center", background: BRAND.bg, borderRadius: 7 }}>
        <div style={{ width: 16, height: 16, borderRadius: 9999, background: BRAND.dot }} />
      </div>
    ),
    size,
  );
}
