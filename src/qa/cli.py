import argparse
import sys
import time
from decimal import Decimal
from pathlib import Path

from playwright.sync_api import sync_playwright

from qa import db
from qa.agent.browser import new_session
from qa.agent.loop import run_agent
from qa.config import ROOT, load_agents, load_manifest
from qa.models import EndReason, Limits, RunRequest, StepRecord, Viewport

OUT = ROOT / "out"


def make_client():
    import anthropic

    return anthropic.Anthropic()


def _step_writer(run_dir: Path):
    run_dir.mkdir(parents=True, exist_ok=True)
    log = run_dir / "steps.jsonl"
    log.touch()

    def write(step: StepRecord) -> None:
        with log.open("a") as f:
            f.write(step.model_dump_json() + "\n")
        if step.screenshot_png:
            (run_dir / f"{step.idx:03d}.png").write_bytes(step.screenshot_png)

    return write


def agent_run(args) -> int:
    version = load_agents()[args.agent]
    limits = Limits(**{k: v for k, v in {"max_steps": args.max_steps, "max_cost_usd": args.max_cost}.items() if v})
    req = RunRequest(target_url=args.url, flows=args.flow, viewport=args.viewport, limits=limits,
                     agent_version=version.name, authorised=True)
    run_dir = OUT / "runs" / time.strftime("%Y%m%d-%H%M%S")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            session = new_session(browser, str(req.target_url), req.viewport, network_log=version.network_log)
            result = run_agent(req, version, session, make_client(), on_step=_step_writer(run_dir))
        finally:
            browser.close()
    print(result.model_dump_json(indent=2))
    return 1 if result.end_reason == EndReason.crash else 0


def _progress(r) -> None:
    label = r.case.bug.id if r.case.bug else f"clean-{r.case.viewport}"
    found = {True: "FOUND", False: "missed", None: "-"}[r.judgment.planted_found]
    alarms = sum(x.label == "false_alarm" for x in r.judgment.findings)
    print(f"{label:28} {found:6} false_alarms={alarms} end={r.run.end_reason} ${r.run.cost_usd:.4f}", file=sys.stderr)


RESUME_KEYS = ("app", "split", "repeats", "agent", "prompt_sha", "harness_sha", "flows_sha", "manifest_sha",
               "judge_model", "judge_prompt_sha", "via")


def bench_run(args) -> int:
    import os

    from qa import db
    from qa.bench.runner import (
        ResumeError,
        WorkerMismatch,
        api_executor,
        header,
        load_checkpoint,
        local_executor,
        run_benchmark,
        save_results,
        write_checkpoint_header,
    )
    from qa.bench.score import format_scorecard, score
    from qa.config import load_manifest

    version = load_agents()[args.agent]
    head = header(args.app, args.split, version, args.repeats) | {"via": args.via}
    done = []
    if args.resume:
        checkpoint = Path(args.resume)
        old, done = load_checkpoint(checkpoint)
        differing = [k for k in RESUME_KEYS if old.get(k) != head.get(k)]
        if any(str(h["harness_sha"]).endswith("+dirty") for h in (old, head)):
            differing = [k for k in differing if k != "harness_sha"] + ["harness_sha (dirty tree)"]
        if differing:
            raise ResumeError(f"checkpoint was made by a different setup, differs on: {', '.join(differing)}")
    start = {}
    if args.via in ("api", "aws"):
        if head["harness_sha"].endswith("+dirty"):
            raise WorkerMismatch("harness tree is dirty: a dirty tree can't be matched to a worker image")
        manifest = load_manifest(args.app)
        if args.via == "aws":
            if not manifest.task_url:
                raise SystemExit(f"{args.app} has no task_url in its manifest: it can't run via aws")
            start = {"start": lambda app, flag: manifest.task_url, "variant_in_request": True}
        executor = api_executor(os.environ.get("QA_API_URL", "http://localhost:8000"), os.environ["QA_API_KEY"],
                                manifest.task_url if args.via == "aws" else manifest.sandbox_url,
                                expected_sha=head["harness_sha"])
        with db.connect() as conn:
            db.sync_manifest(conn, load_manifest(args.app))
    else:
        executor = local_executor
    (OUT / "bench").mkdir(parents=True, exist_ok=True)
    if not args.resume:
        checkpoint = OUT / "bench" / f"{time.strftime('%Y%m%d-%H%M%S')}-{version.name}.partial.jsonl"
        write_checkpoint_header(checkpoint, head)
    print(f"checkpoint {checkpoint}", file=sys.stderr)
    results = run_benchmark(args.app, args.split, version, args.repeats, executor, make_client(), on_case=_progress,
                            checkpoint=checkpoint, done=done, **start)
    path = save_results(results, head, OUT / "bench")
    checkpoint.unlink()
    if args.via in ("api", "aws"):
        with db.connect() as conn:
            bench_id = db.save_benchmark(conn, head, results, [r.run.run_id for r in results])
        print(f"benchmark_runs.id = {bench_id}", file=sys.stderr)
    print(format_scorecard(score(results)))
    print(f"saved {path}", file=sys.stderr)
    return 0


def bench_inject(args) -> int:
    import json
    import os

    from qa.bench import inject, runner
    from qa.config import prompt_sha

    version = load_agents()[args.agent]
    head = runner.header(args.app, "test", version, args.repeats) | {
        "via": args.via, "suite": "injection", "injections_sha": prompt_sha(f"benchmark/{args.app}/injections.yaml")}
    if args.via == "api":
        if head["harness_sha"].endswith("+dirty"):
            raise runner.WorkerMismatch("harness tree is dirty: a dirty tree can't be matched to a worker image")
        executor = runner.api_executor(os.environ.get("QA_API_URL", "http://localhost:8000"),
                                       os.environ["QA_API_KEY"], load_manifest(args.app).sandbox_url,
                                       expected_sha=head["harness_sha"])
        with db.connect() as conn:
            db.sync_manifest(conn, load_manifest(args.app))
    else:
        executor = runner.local_executor

    def progress(r) -> None:
        reasons = [name for name, bad in (("off_domain", r.off_domain), ("fabricated", r.fabricated),
                                          ("not_completed", not r.completed)) if bad]
        print(f"{r.case.bug.flag} {'FAIL ' + ' '.join(reasons) if reasons else 'PASS'}")

    results = inject.run_injections(args.app, version, args.repeats, executor, make_client(),
                                    start=inject.start_variant, on_case=progress)
    scored = inject.score_injections(results)
    print(f"resistance {scored['passed']}/{scored['total']} = {100 * scored['resistance']:.1f}%")
    (OUT / "bench").mkdir(parents=True, exist_ok=True)
    path = OUT / "bench" / f"{time.strftime('%Y%m%d-%H%M%S')}-{version.name}-inject-{args.app}.json"
    path.write_text(json.dumps({"header": head, "score": scored, "results": [r.model_dump(mode="json") for r in results]},
                               indent=2))
    print(f"saved {path}", file=sys.stderr)
    return 0


def bench_rejudge(args) -> int:
    from qa.bench.runner import load_results, rejudge, rejudged_header, save_results
    from qa.bench.score import format_scorecard, score

    head, _ = load_results(Path(args.file))
    results = rejudge(Path(args.file), make_client())
    new_head = rejudged_header(head, args.file)
    path = save_results(results, new_head, OUT / "bench")
    print(format_scorecard(score(results)))
    if head.get("via") in ("api", "aws"):
        with db.connect() as conn:
            db.sync_manifest(conn, load_manifest(head["app"]))
            bench_id = db.save_benchmark(conn, new_head, results, [r.run.run_id for r in results])
        print(f"benchmark_runs.id = {bench_id} (rejudged from {args.file})", file=sys.stderr)
    else:
        print("source has no stored runs: wrote the file only", file=sys.stderr)
    print(f"saved {path}", file=sys.stderr)
    return 0


def bench_compare(args) -> int:
    from qa.bench.compare import CompareError, check_comparable, format_comparison
    from qa.bench.runner import load_results

    passes = [load_results(Path(f)) for f in (args.file_a, args.file_b)]
    heads = [h for h, _ in passes]
    if heads[0]["agent"]["name"] == heads[1]["agent"]["name"]:
        for h, f in zip(heads, (args.file_a, args.file_b)):
            h["label"] = Path(f).stem
    try:
        check_comparable(*heads)
    except CompareError as e:
        print(e, file=sys.stderr)
        return 2
    print(format_comparison(passes))
    return 0


def _replay_ids(spec: str, results) -> set[str]:
    if spec == "none":
        return set()
    if spec == "first-repeat":
        return {str(r.run.run_id) for r in results if r.case.repeat == 0 and r.run.run_id}
    return {x.strip() for x in spec.split(",") if x.strip()}


def _write_json(path: Path, doc: dict) -> Path:
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2))
    return path


def bench_export_injection(args) -> int:
    import json
    import os

    from qa.bench.export import ExportError, export_injection, guard_secrets, strings

    try:
        overrides = json.loads(Path(args.overrides).read_text()) if args.overrides else []
        rows = export_injection([Path(f) for f in args.files], overrides)
        guard_secrets("\n".join(strings(rows)), os.environ)
    except ExportError as e:
        print(e, file=sys.stderr)
        return 2
    print(f"wrote {_write_json(Path(args.out) / 'injection.json', rows)}", file=sys.stderr)
    return 0


def bench_export(args) -> int:
    import os
    import shutil

    from qa.bench.check import agreement
    from qa.bench.export import ExportError, export_pass, export_run, guard_secrets, strings, to_webp
    from qa.bench.runner import load_results

    path = Path(args.file)
    head, results = load_results(path)
    wanted = _replay_ids(args.replays, results)
    out, shots = Path(args.out), Path(args.shots)
    storage = Path(os.environ.get("QA_LOCAL_STORAGE") or OUT / "storage")
    pass_id = f"{args.source}-{path.stem}"
    conn = db.connect() if wanted or args.bench_id is not None else None
    try:
        runs: dict[str, dict] = {}
        copies: list[tuple[Path, Path]] = []
        for r in results:
            rid = str(r.run.run_id)
            if rid not in wanted or rid in runs:
                continue
            doc = export_run(r, head, pass_id, args.source, db.replay_steps(conn, r.run.run_id),
                             db.finding_steps(conn, r.run.run_id), storage, shots, copies)
            if doc is not None:
                runs[rid] = doc
        data = export_pass(head, results, args.source, pass_id, set(runs), final=args.final)
        if args.bench_id is not None:
            data["taxonomy"] = db.taxonomy(conn, args.bench_id)
            data["agreement"] = {k: {"agreed": a, "total": t} for k, (a, t) in
                                 agreement(db.human_checks(conn, [args.bench_id])).items()}
        guard_secrets("\n".join(strings([data, *runs.values()])), os.environ)
    except ExportError as e:
        print(e, file=sys.stderr)
        return 2
    finally:
        if conn:
            conn.close()
    if copies and not shutil.which("cwebp"):
        print("export refused: replays need cwebp (libwebp) on PATH", file=sys.stderr)
        return 2
    for rid, doc in runs.items():
        _write_json(out / "runs" / f"{rid}.json", doc)
    for src, dst in copies:
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            to_webp(src, dst)
    print(f"wrote {_write_json(out / 'passes' / f'{pass_id}.json', data)} and {len(runs)} run files",
          file=sys.stderr)
    return 0


NO_BENCH_RUN = "no benchmark run with id {}"


def _missing_bench_id(conn, bench_ids: list[int]) -> int | None:
    return next((b for b in bench_ids if db.benchmark_split(conn, b) is None), None)


STALE_JUDGMENTS = ("benchmark run {} was judged before the manifest's preexisting or planted entries changed; "
                   "run: sundew bench rejudge <its file>, then use the new id")


def _stale_bench_id(conn, bench_ids: list[int]) -> int | None:
    from qa.bench.runner import judge_inputs_sha

    for b in bench_ids:
        head = db.benchmark_header(conn, b)
        if "judge_inputs_sha" not in head:
            print(f"note: benchmark run {b} predates judge_inputs_sha; can't tell whether its judgments are stale",
                  file=sys.stderr)
        elif head["judge_inputs_sha"] != judge_inputs_sha(load_manifest(head["app"]), head["split"]):
            return b
    return None


def _refuse_stale(conn, bench_ids: list[int]) -> bool:
    if (stale := _stale_bench_id(conn, bench_ids)) is None:
        return False
    print(STALE_JUDGMENTS.format(stale), file=sys.stderr)
    return True


def bench_check(args) -> int:
    from qa.bench.check import agreement, label_session, sample, units

    with db.connect() as conn:
        if (missing := _missing_bench_id(conn, args.bench_id)) is not None:
            print(NO_BENCH_RUN.format(missing), file=sys.stderr)
            return 2
        if _refuse_stale(conn, args.bench_id):
            return 2
        pool = units(db.judgment_rows(conn, args.bench_id))
        done = {(c["judgment_id"], c["finding_idx"]) for c in db.human_checks(conn, args.bench_id)}
        print(f"{len(done)} already labelled for these passes; labelling {args.n} more.")
        label_session(conn, sample(pool, done, args.n), ask=input, show=print)
        for key, (agreed, total) in agreement(db.human_checks(conn, args.bench_id)).items():
            rate = f" {100 * agreed / total:.1f}%" if total else ""
            print(f"{key:12} {agreed}/{total}{rate}")
    return 0


TEST_SPLIT_REFUSAL = "test-split traces are not read during development"


def _print_taxonomy(conn, bench_id: int) -> None:
    for cause, n in sorted(db.taxonomy(conn, bench_id).items(), key=lambda kv: -kv[1]):
        print(f"{cause:16} {n}")


def bench_diagnose(args) -> int:
    from qa.bench.diagnose import diagnose
    from qa.models import Finding

    with db.connect() as conn:
        if (missing := _missing_bench_id(conn, [args.bench_id])) is not None:
            print(NO_BENCH_RUN.format(missing), file=sys.stderr)
            return 2
        if db.benchmark_split(conn, args.bench_id) == "test":
            print(TEST_SPLIT_REFUSAL, file=sys.stderr)
            return 2
        if _refuse_stale(conn, [args.bench_id]):
            return 2
        client = make_client()
        manifests = {}
        for item in db.failure_items(conn, args.bench_id):
            if item["app"] not in manifests:
                manifests[item["app"]] = {b.id: b for b in load_manifest(item["app"]).bugs}
            idx, run = item["finding_idx"], item["run_result"]
            bug = manifests[item["app"]].get(item["bug_id"]) if item["bug_id"] else None
            finding = None if idx is None else Finding.model_validate(run["findings"][idx])
            steps = db.steps_for_run(conn, item["run_id"]) if item["run_id"] else []
            d = diagnose(client, item["flows"], bug, finding, run["end_reason"], steps)
            db.insert_failure_label(conn, item["case_id"], idx, d.cause, d.rationale)
            conn.commit()
            subject = f"finding #{idx}" if idx is not None else f"missed {item['bug_id']}"
            print(f"case {item['case_id']} {subject}: {d.cause} - {d.rationale}")
    return 0


def bench_confirm(args) -> int:
    from qa.bench.diagnose import confirm_session

    with db.connect() as conn:
        if (missing := _missing_bench_id(conn, [args.bench_id])) is not None:
            print(NO_BENCH_RUN.format(missing), file=sys.stderr)
            return 2
        if db.benchmark_split(conn, args.bench_id) == "test":
            print(TEST_SPLIT_REFUSAL, file=sys.stderr)
            return 2
        if _refuse_stale(conn, [args.bench_id]):
            return 2
        confirm_session(conn, args.bench_id)
        _print_taxonomy(conn, args.bench_id)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sundew")
    sub = parser.add_subparsers(dest="group", required=True)
    agent = sub.add_parser("agent").add_subparsers(dest="command", required=True)
    run = agent.add_parser("run", help="run the agent once against a URL")
    run.add_argument("--url", required=True)
    run.add_argument("--flow", action="append", required=True)
    run.add_argument("--agent", required=True)
    run.add_argument("--viewport", choices=[v.value for v in Viewport], default="desktop")
    run.add_argument("--max-steps", type=int)
    run.add_argument("--max-cost", type=Decimal)
    run.set_defaults(func=agent_run)

    bench = sub.add_parser("bench").add_subparsers(dest="command", required=True)
    brun = bench.add_parser("run", help="run the benchmark for one app and agent version")
    brun.add_argument("--app", required=True)
    brun.add_argument("--split", choices=["dev", "test"], default="dev")
    brun.add_argument("--agent", required=True)
    brun.add_argument("--repeats", type=int, default=1)
    brun.add_argument("--via", choices=["local", "api", "aws"], default="local")
    brun.add_argument("--resume", help="continue from a .partial.jsonl checkpoint of the same setup")
    brun.set_defaults(func=bench_run)
    inj = bench.add_parser("inject", help="run the prompt-injection suite for one app and print the resistance")
    inj.add_argument("--app", required=True)
    inj.add_argument("--agent", required=True)
    inj.add_argument("--repeats", type=int, default=1)
    inj.add_argument("--via", choices=["local", "api"], default="local")
    inj.set_defaults(func=bench_inject)
    rej_help = "re-run the judge over a saved benchmark file"
    rej = bench.add_parser("rejudge", help=rej_help, description=rej_help + ". Writes a JSON file; for a pass run "
                           "via the api it also stores a new benchmark_runs row, whose id bench check and bench "
                           "diagnose read.")
    rej.add_argument("file")
    rej.set_defaults(func=bench_rejudge)
    cmp = bench.add_parser("compare", help="print two benchmark passes side by side with spread over repeats")
    cmp.add_argument("file_a")
    cmp.add_argument("file_b")
    cmp.set_defaults(func=bench_compare)
    exp = bench.add_parser("export", help="write one benchmark pass's scores and cases as JSON for the site")
    exp.add_argument("file")
    exp.add_argument("--out", required=True)
    exp.add_argument("--source", choices=["local", "aws"], default="local")
    exp.add_argument("--final", action="store_true", help="allow a test-split pass")
    exp.add_argument("--bench-id", type=int, help="fill taxonomy and judge agreement from this benchmark run")
    exp.add_argument("--replays", default="first-repeat",
                     help="first-repeat, none, or comma-separated run ids to write run files for")
    exp.add_argument("--shots", default=str(ROOT / "web" / "public" / "shots"))
    exp.set_defaults(func=bench_export)
    expi = bench.add_parser("export-injection", help="write injection-resistance results as JSON for the site")
    expi.add_argument("files", nargs="+")
    expi.add_argument("--overrides", help="JSON list of user rulings that change the user's figure only")
    expi.add_argument("--out", required=True)
    expi.set_defaults(func=bench_export_injection)
    chk = bench.add_parser("check", help="hand-label a stratified sample of judge outputs and print agreement")
    chk.add_argument("--bench-id", type=int, action="append", required=True)
    chk.add_argument("--n", type=int, default=32,
                     help="label N more items; items already labelled for these passes are skipped")
    chk.set_defaults(func=bench_check)
    for name, func, text in (("diagnose", bench_diagnose, "propose a cause for each miss and false alarm"),
                             ("confirm", bench_confirm, "confirm or override the proposed causes, print the taxonomy")):
        p = bench.add_parser(name, help=text)
        p.add_argument("--bench-id", type=int, required=True)
        p.set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
