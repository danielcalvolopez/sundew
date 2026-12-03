"""Write the baseline's test-split pass as site exports (one per app), through the bench's own export_pass and
secret guard. source="baseline" keeps it out of the site's headline, stats, heatmap and pass lists.

uv run python benchmark/playwright-mcp/export_site.py <pass dir>
"""
import hashlib
import json
import sys
from pathlib import Path

from qa.bench.export import export_pass, guard_secrets, strings
from qa.bench.runner import CaseResult
from qa.config import ROOT

AGENT = "playwright-mcp-haiku"
APPS = ("conduit", "shop", "dashboard")


def env_file() -> dict[str, str]:
    pairs = (line.split("=", 1) for line in (ROOT / ".env").read_text().splitlines() if "=" in line
             and not line.lstrip().startswith("#"))
    return {k.strip(): v.strip().strip('"') for k, v in pairs}


def main(pass_dir: str) -> None:
    src = Path(pass_dir)
    base = json.loads((src / "header.json").read_text())
    results = [CaseResult.model_validate_json(x) for x in (src / "cases.jsonl").read_text().splitlines()]
    script = (Path(__file__).parent / "run_pass.py").read_text()
    prompt = script[script.index('PROMPT = """'):script.index('STR = ')]
    docs = []
    for app in APPS:
        head = {
            "agent": {"name": AGENT, "model": base["model"]},
            "app": app, "split": base["split"], "repeats": base["repeats"], "created_at": base["created_at"],
            "via": f"claude -p --bare + {base['playwright_mcp']}", "harness_sha": base["harness_sha"],
            "flows_sha": base["per_app"][app]["flows_sha"], "manifest_sha": base["per_app"][app]["manifest_sha"],
            "prompt_sha": hashlib.sha256(prompt.encode()).hexdigest()[:12],
            "judge_model": base["judge_model"], "judge_prompt_sha": base["judge_prompt_sha"],
        }
        pass_id = f"baseline-{src.name}-{AGENT}-{app}"
        docs.append(export_pass(head, [r for r in results if r.case.app == app], "baseline", pass_id, set(),
                                final=True))
    guard_secrets("\n".join(strings(docs)), env_file())
    for doc in docs:
        out = ROOT / "results" / "passes" / f"{doc['id']}.json"
        out.write_text(json.dumps(doc, indent=2))
        print(out.relative_to(ROOT), doc["score"]["cases"], "cases")


if __name__ == "__main__":
    main(*sys.argv[1:])
