import json
from decimal import Decimal

import pytest

from qa import cli
from qa.bench.compare import CompareError, check_comparable, consistency, format_comparison, per_bug, spread
from qa.bench.judge import FindingLabel, Judgment
from qa.bench.runner import Case, CaseResult
from qa.models import Bug, EndReason, RunResult, Viewport

HEAD = {"app": "conduit", "split": "dev", "harness_sha": "a" * 40, "flows_sha": "b", "manifest_sha": "c",
        "judge_model": "j", "judge_prompt_sha": "d"}


def _run():
    return RunResult(findings=[], end_reason=EndReason.finished, steps=3, tokens_in=1, tokens_out=1,
                     cost_usd=Decimal("0.10"), duration_s=10.0, blocked_navigations=0)


def _judgment(found):
    return Judgment(planted_found=found, planted_finding_index=None, findings=[])


def results(outcomes: dict[str, list[bool]]) -> list[CaseResult]:
    out = [CaseResult(case=Case(app="conduit", bug=None, viewport=Viewport.desktop, repeat=repeat), run=_run(),
                      judgment=_judgment(None)) for repeat in range(max(len(v) for v in outcomes.values()))]
    for id, found in outcomes.items():
        b = Bug(id=id, flag=id, category="logic", difficulty="main_path", location="x", trigger="t", symptom="s",
                reached_by="f1", split="dev")
        out += [CaseResult(case=Case(app="conduit", bug=b, viewport=Viewport.desktop, repeat=repeat), run=_run(),
                           judgment=_judgment(f)) for repeat, f in enumerate(found)]
    return out


def test_spread_over_repeats():
    assert spread([0.6, 0.8, 0.7]) == pytest.approx((0.7, 0.6, 0.8))


def test_consistency_counts_bugs_with_one_outcome_across_repeats():
    assert consistency(results({"a": [True, True, True], "b": [True, False, False]})) == 0.5


def test_consistency_is_none_with_one_repeat():
    assert consistency(results({"a": [True]})) is None


def test_uneven_repeats_do_not_crash():
    r = results({"a": [True, True, True], "b": [True, True]})
    assert per_bug(r) == {"a": (3, 3), "b": (2, 2)}
    assert "b" in format_comparison([(HEAD, r), (HEAD, r)])


def test_table_shape():
    r = results({"a": [True, False], "b": [True, True]})
    text = format_comparison([(HEAD | {"label": "v1"}, r), (HEAD | {"label": "v2"}, r)])
    assert "v1" in text and "v2" in text
    assert "75.0% (50-100%)" in text
    assert "consistency" in text


def test_identical_labels_stay_distinguishable():
    r = results({"a": [True]})
    header = format_comparison([(HEAD, r), (HEAD, r)]).splitlines()[0]
    assert "[1]" in header and "[2]" in header


def test_mismatched_harness_refused():
    with pytest.raises(CompareError, match="harness_sha"):
        check_comparable(HEAD, HEAD | {"harness_sha": "f" * 40})


def test_dirty_harness_refused():
    dirty = HEAD | {"harness_sha": "a" * 40 + "+dirty"}
    with pytest.raises(CompareError, match="dirty"):
        check_comparable(dirty, dirty)


def _only(rs, repeat, bugs: bool):
    return [r for r in rs if r.case.repeat == repeat and bool(r.case.bug) == bugs]


def test_bug_only_repeat_does_not_put_zero_in_clean_spread():
    full = results({"a": [True, True]})
    alarms = [FindingLabel(finding_index=i, label="false_alarm", matched_bug_id=None, rationale="r") for i in range(2)]
    clean0 = [x.model_copy(update={"judgment": _judgment(None).model_copy(update={"findings": alarms})})
              for x in _only(full, 0, False)]
    r = clean0 + _only(full, 0, True) + _only(full, 1, True)
    text = format_comparison([(HEAD, r), (HEAD, r)])
    row = next(line for line in text.splitlines() if line.startswith("false alarms per clean run"))
    assert "2.00 (2.00-2.00)" in row


def test_clean_only_repeat_does_not_put_zero_in_detection_spread():
    full = results({"a": [True, True]})
    r = [x for x in full if x.case.repeat == 0] + _only(full, 1, False)
    assert next(x for x in r if x.case.bug).judgment.planted_found
    row = next(line for line in format_comparison([(HEAD, r), (HEAD, r)]).splitlines()
               if line.startswith("detection rate"))
    assert "100.0% (100-100%)" in row


def test_metric_with_no_values_is_na():
    r = _only(results({"a": [True]}), 0, False)
    row = next(line for line in format_comparison([(HEAD, r), (HEAD, r)]).splitlines()
               if line.startswith("detection rate"))
    assert "n/a" in row


def test_cli_exits_2_on_mismatch(tmp_path, capsys):
    r = [x.model_dump(mode="json") for x in results({"a": [True]})]
    files = []
    for i, sha in enumerate(("a" * 40, "f" * 40)):
        f = tmp_path / f"{i}.json"
        f.write_text(json.dumps({"header": HEAD | {"harness_sha": sha, "agent": {"name": f"v{i}"}}, "results": r}))
        files.append(str(f))
    assert cli.main(["bench", "compare", *files]) == 2
    assert "harness_sha" in capsys.readouterr().err
