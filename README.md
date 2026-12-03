# Sundew

An AI agent that tests a web app the way a QA tester would. You give it a URL and a few plain-English flows, such
as "sign up, add an item to the cart, pay". It drives a real browser through them and reports the bugs it finds.

The proof that it works is an open benchmark. Demo apps have bugs planted on purpose, each switched on by one
environment variable. Every agent version is scored on how many planted bugs it finds, how many false alarms it
raises and what a run costs. A separate model acts as the judge, and its prompt and model stay fixed so that scores
compare across versions. Some bugs are held back as a test set and are never looked at while an agent is being tuned.

## Where it stands

- **Three agent versions on Haiku, all frozen** ([below](#agent-versions)). `v2-haiku` is the agent. A fourth,
  `v4-haiku`, is built but not measured yet.
- **The headline is the `test` split of three apps:** 27 planted bugs, including 14 on a held-out dashboard that
  no agent was developed against ([below](#the-apps-and-their-bugs)).
- **The headline pass is final** (3 versions × 3 apps × 3 repeats, from one pinned commit). Each cell is the
  detection rate, mean over the repeats with the min–max in brackets (none when all three agree), and the agent's
  mean cost per run:

  | Version | Conduit (7 bugs) | Shop (6 bugs) | Dashboard (14 bugs) |
  | --- | --- | --- | --- |
  | `v1-haiku` | 95% (86–100%), $0.0225 | 67%, $0.0130 | 64%, $0.0158 |
  | `v2-haiku` | 100%, $0.0346 | 78% (67–83%), $0.0182 | 71%, $0.0262 |
  | `v3-haiku` | 95% (86–100%), $0.0437 | 72% (50–83%), $0.0254 | 62% (57–64%), $0.0318 |

  v2 has the highest mean on every app, but only two gaps are outside the spread over repeats, both on the
  dashboard: v2 over v1 (one bug), and v2 over v3's whole range. Every other gap is noise. One bug is 14 points on
  Conduit, 17 on the shop and 7 on the dashboard (about 3.7 over all 27).
- **For comparison, plain Claude Code with Playwright MCP** (`playwright-mcp-haiku`) ran the same pass: same
  model, cases, judge and scoring. It detected 100% on Conduit, 67% on the shop and 74% (71–79%) on the
  dashboard, at $0.0249, $0.0146 and $0.0203 a run, with more false alarms per clean run than v2 (1.33, 1.17 and 0,
  against 0, 0.17 and 0). Five of its eight Conduit false alarms report a real inconsistency in the app's date
  formats that is not on the list of existing bugs. Its scripts are in `benchmark/playwright-mcp/`.
- **This is a published record, not a live leaderboard.** The planted bugs, their triggers and symptoms are public,
  so future scores on these apps are not held out.
- **A [static site](https://web-zeta-ashy-10.vercel.app)** in [`web/`](web/) shows the benchmark, replays recorded runs
  on a timeline with a marker at each finding, and holds a
  [case study](https://web-zeta-ashy-10.vercel.app/case-study) of what moved the numbers and what didn't. It is built from the results in
  `results/` and the replay frames in `web/public/shots/`.
- **Next: an MCP server** that gives your own Claude Code Sundew's browser and reporting tools, on your own plan. It
  will get two benchmark rows of its own (Haiku, and Sonnet as the product row), kept separate from the API rows
  above, which show how the agent got here, not what you install.

## How it works

### One run

```
 sundew bench run  (your machine)
     │  POST /runs                               ▲  GET /runs/{id}, /runs/{id}/findings
     ▼                                           │
 ┌──────────────────┐                            │
 │ API  (FastAPI)   │────────────────────────────┘
 └────────┬─────────┘
          │ enqueue
          ▼
 ┌──────────────────┐
 │ Queue            │  ElasticMQ locally, SQS on AWS
 └────────┬─────────┘
          ▼
 ┌──────────────────┐      steps, findings     ┌──────────────────────────────┐
 │ Worker           │ ───────────────────────▶ │ Postgres                     │
 │ the agent loop:  │      screenshots         ├──────────────────────────────┤
 │ Claude tool use, │ ───────────────────────▶ │ Storage (local dir, or S3)   │
 │ step/time/cost   │                          └──────────────────────────────┘
 │ caps, loop check │
 └────────┬─────────┘
          │ Playwright over a websocket
          ▼
 ┌──────────────────┐
 │ Sandbox          │  one throwaway browser container per run; no internet route
 │                  │  (locally an internal Docker network, on AWS an allowlist proxy)
 └────────┬─────────┘
          ▼
 ┌──────────────────┐
 │ Demo app         │  one planted bug switched on by its QA_BUG flag, or none for a clean run
 └──────────────────┘
```

Page content reaches the model only inside an untrusted wrapper, and a domain guard blocks navigation off the
target site. With `--via local` the CLI skips the API, queue and sandbox and drives a browser on your machine.

### From a pass to the site

```
 benchmark/<app>/manifest.yaml + flows.yaml
     │  one case per bug in the split, plus clean cases, × repeats
     ▼
 one run per case (above)
     ▼
 Judge (Sonnet, fixed prompt): each finding → matches the planted bug / preexisting bug / false alarm
     ▼
 Pass file  out/bench/<time>-<agent>.json
     │  header: harness_sha, flows_sha, manifest_sha, judge_model, judge_prompt_sha
     │
     ├──▶ bench compare · check · diagnose · confirm      scores, judge agreement, failure causes
     │
     └──▶ bench export ──▶ results/*.json + web/public/shots/*.webp
                                  ▼
                           web/: Next.js static export ──▶ web/out/  (no server, no runtime API calls)
```

`bench export` refuses a `test` pass unless given `--final`, and fails without writing anything if a file would
contain a secret from `.env`.

### The parts

| Part | Where | What it does |
| --- | --- | --- |
| Agent | `src/qa/agent/` | The tool-use loop, the browser tools, the test planner (v2, v3), budgets and the domain guard |
| API | `src/qa/api/` | Takes a run, queues it, and serves its status and findings |
| Worker | `src/qa/worker/` | Pulls a run, starts a sandbox, runs the agent, stores steps, findings and screenshots |
| Proxy | `src/qa/proxy/` | Egress allowlist for the sandbox on AWS |
| Benchmark | `benchmark/`, `src/qa/bench/` | Manifests and flows per app, the runner, judge, scoring, injection suite and export |
| Prompts | `src/qa/prompts/` | One prompt per agent version, plus the judge's and the diagnoser's |
| Demo apps | `apps/` | Conduit (a blog), a shop and a dashboard, each with planted bugs |
| Results | `results/` | The exported passes, replays and injection results the site is built from |
| Site | `web/` | Home page with the benchmark, `/runs/[id]` timeline replay, `/case-study` |
| Infrastructure | `infra/` | Terraform for AWS ECS Fargate. A shop pass ran there in week 3, then the stack was destroyed; the site shows that run as replays marked "ran on AWS" |

### Agent versions

| Version | Model | The one idea it adds | Status |
| --- | --- | --- | --- |
| `v1-haiku` | Haiku | A plain tool-use loop over the flows | Frozen, the baseline |
| `v2-haiku` | Haiku | Writes a test plan, then checks each step against its expected result | Frozen, the agent |
| `v3-haiku` | Haiku | v2 plus one invalid-input probe per form | Rejected: failed its freeze rule on false alarms |
| `v4-haiku` | Haiku | v3 plus the page's failed requests and console errors | Built, not measured yet |

### The apps and their bugs

| App | Role | `dev` bugs (for tuning) | `test` bugs (the headline) | Existing bugs logged |
| --- | --- | --- | --- | --- |
| Conduit | Developed against | 10 | 7 | 4 |
| Shop | Developed against | 10 | 6 | 8 |
| Dashboard | Held out: never used for development | none | 14 | 3, from clean runs after the freeze |

Each app has 4 user flows. Existing bugs are real bugs in the app as shipped; a finding that matches one is not
counted as a false alarm.

## Running it locally

You need Python 3.12, [uv](https://docs.astral.sh/uv/), Docker and an Anthropic API key. Exporting replays also
needs `cwebp` (from libwebp).

```bash
cp .env.example .env          # then add your ANTHROPIC_API_KEY
uv sync
uv run playwright install chromium

# Browser on this machine; the demo app's containers are started for each case
uv run --env-file .env sundew bench run --app conduit --split dev --agent v1-haiku

# The full path: API -> queue -> worker -> sandboxed browser
docker/build.sh
docker compose -p qa-test-agent up -d
uv run --env-file .env alembic upgrade head
uv run --env-file .env sundew bench run --app conduit --split dev --agent v1-haiku --via api

# Compare two passes, then export one for the site
uv run --env-file .env sundew bench compare out/bench/<a>.json out/bench/<b>.json
uv run --env-file .env sundew bench export out/bench/<pass>.json --out results --shots web/public/shots

# The Playwright MCP comparison (needs the claude CLI and npx; uses ANTHROPIC_API_KEY from .env)
uv run python benchmark/playwright-mcp/run_pass.py test 3 conduit shop dashboard
uv run python benchmark/playwright-mcp/export_site.py out/pw-baseline/pw-runs/<pass>
```

A benchmark pass costs real API credit, roughly $0.01 to $0.03 a run on Haiku. Screenshots for replays go to the
`--shots` directory. The site's build steps are in [`web/README.md`](web/README.md).

## Documentation

- Deploying to AWS: [`infra/README.md`](infra/README.md)

## Licence

MIT for this project. The demo apps under `apps/` keep their own licences; see [`LICENSE`](LICENSE).
