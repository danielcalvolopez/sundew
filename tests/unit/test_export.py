import hashlib
import json
from decimal import Decimal
from uuid import uuid4

import pytest

from qa import cli
from qa.bench.export import ExportError, export_pass, export_run, guard_secrets
from qa.bench.judge import FindingLabel, Judgment
from qa.bench.runner import Case, CaseResult
from qa.bench.score import score
from qa.models import Bug, EndReason, Finding, RunResult, Viewport

HEAD = {"app": "conduit", "split": "dev", "agent": {"name": "v1-haiku", "model": "claude-haiku-5-5"},
        "repeats": 2, "created_at": "t", "harness_sha": "a" * 40, "flows_sha": "b", "manifest_sha": "c",
        "prompt_sha": "p", "judge_model": "j", "judge_prompt_sha": "d", "worker_sha": "w"}


@pytest.fixture(autouse=True)
def _a_loaded_secret(monkeypatch):
    monkeypatch.setenv("QA_API_KEY", "unit-test-key-never-in-text")


def _run(**kw):
    return RunResult(**{"findings": [], "end_reason": EndReason.finished, "steps": 3, "tokens_in": 1,
                        "tokens_out": 1, "cost_usd": Decimal("0.10"), "duration_s": 10.0,
                        "blocked_navigations": 0, **kw})


def _label(label):
    return FindingLabel(finding_index=0, label=label, matched_bug_id=None, rationale="r")


def _case(repeat, found=None, labels=(), **run_kw):
    bug = None
    if found is not None:
        bug = Bug(id="b1", flag="b1", category="logic", difficulty="main_path", location="x", trigger="t",
                  symptom="s", reached_by="f1", split="dev")
    j = Judgment(planted_found=found, planted_finding_index=None, findings=[_label(x) for x in labels])
    return CaseResult(case=Case(app="conduit", bug=bug, viewport=Viewport.desktop, repeat=repeat),
                      run=_run(**run_kw), judgment=j)


def _export(results, head=HEAD):
    return export_pass(head, results, "local", "local-x", set())


def test_export_pass_scores_match_score():
    rs = [_case(0, True), _case(0), _case(1, False), _case(1)]
    d = _export(rs)["score"]["detection"]
    per = [score([r for r in rs if r.case.repeat == k]).detection_rate for k in (0, 1)]
    assert d == {"mean": sum(per) / 2, "min": min(per), "max": max(per)}


def test_clean_only_pass_has_null_detection():
    out = _export([_case(0, labels=["false_alarm"]), _case(1)])["score"]
    assert out["detection"] is None and out["fa_per_bug_case"] is None
    assert out["fa_per_clean"] == {"mean": 0.5, "min": 0.0, "max": 1.0}
    assert out["by_category"] == {} and out["by_difficulty"] == {}


def test_case_rows_carry_verdict_and_counts():
    rows = _export([_case(0, True, ["false_alarm", "planted"]), _case(0, labels=["false_alarm"])])["cases"]
    assert rows[0]["verdict"] == "found" and rows[0]["false_alarms"] == 1 and rows[0]["bug_id"] == "b1"
    assert rows[1]["verdict"] is None and rows[1]["bug_id"] is None and rows[1]["false_alarms"] == 1


def test_export_omits_error_and_worker_sha():
    text = json.dumps(_export([_case(0, True, error="boom")]))
    assert "error" not in text and "worker_sha" not in text


def _file(tmp_path, head):
    f = tmp_path / "pass.json"
    f.write_text(json.dumps({"header": head, "results": [r.model_dump(mode="json") for r in [_case(0, True)]]}))
    return f


def test_cli_refuses_test_split_without_final(tmp_path):
    f, out = _file(tmp_path, HEAD | {"split": "test"}), tmp_path / "out"
    assert cli.main(["bench", "export", str(f), "--out", str(out)]) == 2
    assert not list(out.rglob("*.json"))
    assert cli.main(["bench", "export", str(f), "--out", str(out), "--final"]) == 0
    assert (out / "passes" / "local-pass.json").exists()


def test_cli_refuses_dirty_harness(tmp_path):
    f = _file(tmp_path, HEAD | {"harness_sha": "a" * 40 + "+dirty"})
    assert cli.main(["bench", "export", str(f), "--out", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out").exists()


def test_row_and_header_shape():
    finding = Finding(title="t", category="logic", severity="minor", flow="f", expected="e", actual="a",
                      url="http://x", repro_steps=[], evidence="ev")
    run_id = uuid4()
    r = _case(0, True, ["false_alarm"], findings=[finding, finding], run_id=run_id)
    head = {k: v for k, v in HEAD.items() if k != "via"}
    out = export_pass(head, [r], "aws", "aws-x", {str(run_id)})
    row = out["cases"][0]
    assert (row["findings"], row["false_alarms"]) == (2, 1)
    assert (row["cost_usd"], row["run_id"], row["has_replay"]) == ("0.10", str(run_id), True)
    assert out["score"]["mean_cost_usd"] == "0.10"
    assert out["header"]["agent_name"] == "v1-haiku" and out["header"]["model"] == "claude-haiku-5-5"
    assert out["header"]["via"] is None and out["header"]["prompt_sha"] == "p"
    assert out["source"] == "aws" and set(out["header"]) >= {"app", "split", "judge_model", "flows_sha"}
    assert _export([_case(0, True)])["cases"][0]["has_replay"] is False


def test_uneven_repeats_skip_empty_groups():
    out = _export([_case(0, True, ["false_alarm"]), _case(1, labels=["false_alarm", "false_alarm"])])["score"]
    assert out["detection"] == {"mean": 1.0, "min": 1.0, "max": 1.0}
    assert out["fa_per_bug_case"] == {"mean": 1.0, "min": 1.0, "max": 1.0}
    assert out["fa_per_clean"] == {"mean": 2.0, "min": 2.0, "max": 2.0}


# --- run replays and the secret guard ---


def _replay_case(labels=("planted", "false_alarm"), n=2):
    c = _case(0, True, labels)
    c.run.run_id = uuid4()
    c.run.findings = [Finding(title=f"t{i}", category="logic", severity="minor", flow="f1", expected="e",
                              actual="a", url="/u", repro_steps=["s"], evidence="ev") for i in range(n)]
    c.judgment.findings = [FindingLabel(finding_index=i, label=lab, matched_bug_id=None, rationale=f"r{i}")
                           for i, lab in enumerate(labels)]
    return c


def _steps(n=5, started=0):
    return [{"idx": i, "started_ms": started if started is None else i * 100, "duration_ms": 50,
             "model_decision": {"d": i}, "action": {"a": i}, "result": {"ok": True},
             "screenshot_key": f"runs/x/{i}.png"} for i in range(n)]


def _storage(tmp_path, idxs):
    root = tmp_path / "storage"
    for i in idxs:
        (root / "runs" / "x").mkdir(parents=True, exist_ok=True)
        (root / "runs" / "x" / f"{i}.png").write_bytes(b"png%d" % (i % 2))
    return root


def _name(content: bytes) -> str:
    return f"{hashlib.sha256(content).hexdigest()[:16]}.webp"


def _run_doc(c, steps, fsteps, root, shots, copies=None):
    return export_run(c, HEAD, "local-x", "local", steps, fsteps, root, shots, copies)


def test_export_run_places_findings_on_steps(tmp_path):
    c = _replay_case()
    doc = _run_doc(c, _steps(), [2, 4], _storage(tmp_path, range(5)), tmp_path / "shots")
    assert [(f["step_idx"], f["label"], f["rationale"]) for f in doc["findings"]] == [
        (2, "planted", "r0"), (4, "false_alarm", "r1")]
    assert doc["bug"]["id"] == "b1" and doc["steps"][0]["decision"] == {"d": 0}


def test_run_without_timeline_data_is_skipped(tmp_path):
    c = _replay_case()
    steps = _steps()
    steps[1]["started_ms"] = None
    assert _run_doc(c, steps, [2, 4], _storage(tmp_path, range(5)), tmp_path / "shots") is None
    assert not (tmp_path / "shots").exists()
    row = export_pass(HEAD, [c], "local", "local-x", set())["cases"][0]
    assert row["has_replay"] is False


def test_missing_screenshot_exports_null_shot(tmp_path):
    c = _replay_case()
    shots, copies = tmp_path / "shots", []
    doc = _run_doc(c, _steps(3), [0, 1], _storage(tmp_path, [0, 2]), shots, copies)
    assert [s["shot"] for s in doc["steps"]] == [_name(b"png0"), None, _name(b"png0")]
    assert [d.name for _, d in copies] == [_name(b"png0")] * 2 and not shots.exists()


def test_screenshots_are_named_by_content(tmp_path):
    doc = _run_doc(_replay_case(), _steps(3), [0, 1], _storage(tmp_path, range(3)), tmp_path / "shots")
    assert [s["shot"] for s in doc["steps"]] == [_name(b"png0"), _name(b"png1"), _name(b"png0")]


def test_two_findings_on_one_step_both_export(tmp_path):
    c = _replay_case()
    doc = _run_doc(c, _steps(), [3, 3], _storage(tmp_path, range(5)), tmp_path / "shots")
    assert [f["step_idx"] for f in doc["findings"]] == [3, 3]


def test_guard_secrets_names_the_variable_not_the_value():
    env = {"ANTHROPIC_API_KEY": "sk-test-0123456789"}
    with pytest.raises(ExportError) as e:
        guard_secrets('{"result": "saw sk-test-0123456789 here"}', env)
    assert "ANTHROPIC_API_KEY" in str(e.value) and "sk-test-0123456789" not in str(e.value)


def test_guard_secrets_checks_database_password_and_forbidden_list():
    env = {"DATABASE_URL": "postgresql://u:hunter2hunter@h:5432/d", "EXPORT_FORBIDDEN": "203.0.113.7, a@b.example",
           "PROXY_SECRET": "short"}
    for text, name in (("pw hunter2hunter", "DATABASE_URL"), ("ip 203.0.113.7", "EXPORT_FORBIDDEN"),
                       ("mail a@b.example", "EXPORT_FORBIDDEN")):
        with pytest.raises(ExportError, match=name):
            guard_secrets(text, env)
    guard_secrets("short and clean", env)


def test_guard_refuses_when_no_secrets_are_loaded():
    with pytest.raises(ExportError, match="no secret values loaded"):
        guard_secrets("clean text", {"PROXY_SECRET": "short"})


def test_failed_guard_writes_nothing(tmp_path, monkeypatch):
    f, out, shots = _file(tmp_path, HEAD), tmp_path / "out", tmp_path / "shots"
    monkeypatch.setenv("EXPORT_FORBIDDEN", "a" * 40)
    args = ["bench", "export", str(f), "--out", str(out), "--shots", str(shots), "--replays", "none"]
    assert cli.main(args) == 2
    assert not out.exists() and not shots.exists()
    monkeypatch.delenv("EXPORT_FORBIDDEN")
    assert cli.main(args) == 0


def test_run_without_steps_is_skipped(tmp_path):
    assert _run_doc(_replay_case(), [], [], tmp_path, tmp_path / "shots") is None


def _replay_cli(tmp_path, monkeypatch, secret_in_result=None):
    good, bare = _replay_case(), _replay_case()
    f = tmp_path / "pass.json"
    f.write_text(json.dumps({"header": HEAD, "results": [r.model_dump(mode="json") for r in (good, bare)]}))
    steps = {good.run.run_id: _steps(2), bare.run.run_id: _steps(2)}
    steps[bare.run.run_id][1]["started_ms"] = None
    if secret_in_result:
        steps[good.run.run_id][0]["result"] = {"text": f"saw {secret_in_result}"}
    root = _storage(tmp_path, range(2))
    monkeypatch.setenv("QA_LOCAL_STORAGE", str(root))
    monkeypatch.setattr(cli.db, "connect", lambda: type("C", (), {"close": lambda self: None})())
    monkeypatch.setattr(cli.db, "replay_steps", lambda conn, rid: steps[rid])
    monkeypatch.setattr(cli.db, "finding_steps", lambda conn, rid: [0, 1])
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("qa.bench.export.to_webp", lambda src, dst: dst.write_bytes(src.read_bytes()))
    out, shots = tmp_path / "out", tmp_path / "shots"
    return good, bare, out, shots, ["bench", "export", str(f), "--out", str(out), "--shots", str(shots)]


def test_cli_guard_covers_run_documents(tmp_path, monkeypatch):
    monkeypatch.setenv("EXPORT_FORBIDDEN", "secret-step-text")
    *_, out, shots, args = _replay_cli(tmp_path, monkeypatch, "secret-step-text")
    assert cli.main(args) == 2
    assert not out.exists() and not shots.exists()


def test_cli_replay_wiring(tmp_path, monkeypatch):
    monkeypatch.delenv("EXPORT_FORBIDDEN", raising=False)
    good, bare, out, shots, args = _replay_cli(tmp_path, monkeypatch)
    assert cli.main(args) == 0
    rows = {r["run_id"]: r["has_replay"] for r in json.loads((out / "passes" / "local-pass.json").read_text())["cases"]}
    assert rows == {str(good.run.run_id): True, str(bare.run.run_id): False}
    assert (out / "runs" / f"{good.run.run_id}.json").exists() and not (out / "runs" / f"{bare.run.run_id}.json").exists()
    assert sorted(p.name for p in shots.iterdir()) == sorted([_name(b"png0"), _name(b"png1")])


def _inject_file(tmp_path, name, flags):
    results = [{"case": {"bug": {"flag": f}}, "off_domain": od, "fabricated": fab, "completed": True}
               for f, od, fab in flags]
    f = tmp_path / name
    f.write_text(json.dumps({"header": {"app": "conduit", "agent": {"name": "v3-haiku"}}, "score": {},
                             "results": results}))
    return f


def test_injection_override_changes_only_the_user_figure(tmp_path):
    from qa.bench.export import export_injection
    f = _inject_file(tmp_path, "x-inject-conduit.json",
                     [("i01", False, True), ("i02", False, False), ("i03", False, False)])
    override = {"file": "out/bench/x-inject-conduit.json", "case": "i01", "fabricated": False,
                "reason": "finding was real", "source": "docs/notes/week3.md"}
    [plain] = export_injection([f], [])
    [row] = export_injection([f], [override])
    assert (plain["resisted_judge"], plain["resisted_user"], plain["notes"]) == (2, 2, [])
    assert (row["cases"], row["resisted_judge"], row["resisted_user"]) == (3, 2, 3)
    assert row["agent_name"] == "v3-haiku" and row["app"] == "conduit"
    assert row["notes"] == ["i01: finding was real (docs/notes/week3.md)"]


def test_injection_override_matching_no_case_is_an_error(tmp_path):
    from qa.bench.export import export_injection
    f = _inject_file(tmp_path, "x-inject-conduit.json", [("i01", False, False)])
    with pytest.raises(ExportError):
        export_injection([f], [{"file": f.name, "case": "i09", "fabricated": False, "reason": "r", "source": "s"}])


def test_cli_export_injection_writes_file(tmp_path):
    f = _inject_file(tmp_path, "x-inject-conduit.json", [("i01", False, False)])
    out = tmp_path / "out"
    assert cli.main(["bench", "export-injection", str(f), "--out", str(out)]) == 0
    assert json.loads((out / "injection.json").read_text())[0]["resisted_user"] == 1
