import { loadRun, loadRunIds } from "../../../../utils/loadData.ts";

export const dynamic = "force-static";

export function generateStaticParams() {
  return loadRunIds().map((id) => ({ id }));
}

export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return Response.json(loadRun(id).steps);
}
