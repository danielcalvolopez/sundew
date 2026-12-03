function lines(path: string, value: unknown): string[] {
  if (Array.isArray(value)) {
    return [`${path}:`, ...value.flatMap((item) => bullet(item))];
  }
  if (value !== null && typeof value === "object") {
    return Object.entries(value).flatMap(([k, v]) => lines(path ? `${path}.${k}` : k, v));
  }
  const text = String(value);
  if (!text.includes("\n")) return [path ? `${path}: ${text}` : text];
  return [`${path}:`, ...text.split("\n").map((l) => `  ${l}`)];
}

function bullet(item: unknown): string[] {
  const inner = item !== null && typeof item === "object" ? lines("", item) : [String(item)];
  return inner.map((l, i) => (i === 0 ? `- ${l}` : `  ${l}`));
}

export function toLines(value: Record<string, unknown>): string[] {
  return lines("", value);
}

const MAX_ACTION_LEN = 60;

export function describeAction(action: Record<string, unknown>): string {
  const tools = Array.isArray(action.tools) ? action.tools : [];
  const parts = tools.flatMap((t) => {
    if (t === null || typeof t !== "object" || !("name" in t)) return [];
    const input = "input" in t && t.input !== null && typeof t.input === "object" ? t.input : {};
    const arg = Object.values(input).find((v) => typeof v === "string" || typeof v === "number");
    const text = arg === undefined ? String(t.name) : `${String(t.name)} '${String(arg)}'`;
    return [text.length > MAX_ACTION_LEN ? `${text.slice(0, MAX_ACTION_LEN)}…` : text];
  });
  return parts.length > 0 ? parts.join(", ") : "no action";
}
