from decimal import Decimal

import pytest

from qa.bench.judge import FindingLabel, Judgment
from qa.bench.runner import Case, CaseResult
from qa.bench.score import format_scorecard, score
from qa.models import Bug, EndReason, RunResult, Viewport


def bug(id, category, difficulty):
    return Bug(id=id, flag=id, category=category, difficulty=difficulty, location="x", trigger="t", symptom="s",
               reached_by="f1", split="dev")


def run(end=EndReason.finished, cost="0.10", duration=10.0):
    return RunResult(findings=[], end_reason=end, steps=3, tokens_in=1, tokens_out=1, cost_usd=Decimal(cost),
                     duration_s=duration, blocked_navigations=0)


def judged(found, false_alarms):
    labels = [FindingLabel(finding_index=i, label="false_alarm", matched_bug_id=None, rationale="r")
              for i in range(false_alarms)]
    return Judgment(planted_found=found, planted_finding_index=None, findings=labels)


def result(b, viewport, found, false_alarms, end=EndReason.finished):
    return CaseResult(case=Case(app="conduit", bug=b, viewport=viewport, repeat=0), run=run(end),
                      judgment=judged(found, false_alarms))


RESULTS = [
    result(bug("a", "logic", "main_path"), Viewport.desktop, True, 0),
    result(bug("b", "forms", "deep"), Viewport.desktop, False, 1),
    result(None, Viewport.desktop, None, 2),
    result(None, Viewport.mobile, None, 0),
]


def test_scorecard_values():
    sc = score(RESULTS)
    assert sc.detection_rate == 0.5
    assert sc.by_category == {"logic": 1.0, "forms": 0.0}
    assert sc.by_difficulty == {"main_path": 1.0, "deep": 0.0}
    assert sc.false_alarms_per_clean_run == 1.0
    assert sc.false_alarms_per_bug_case == 0.5
    assert sc.mean_cost_usd == Decimal("0.10")
    assert sc.mean_duration_s == 10.0
    assert sc.reliability == 1.0
    assert sc.end_reasons == {"finished": 4}


@pytest.mark.parametrize("end", [EndReason.crash, EndReason.loop_detected, EndReason.time_cap, EndReason.refusal])
def test_reliability_counts_crash_and_loop_as_unreliable(end):
    results = [result(None, Viewport.desktop, None, 0, end=end), result(None, Viewport.mobile, None, 0)]
    assert score(results).reliability == 0.5


def test_step_and_cost_cap_count_as_reliable():
    results = [result(None, Viewport.desktop, None, 0, end=EndReason.step_cap),
               result(None, Viewport.mobile, None, 0, end=EndReason.cost_cap)]
    assert score(results).reliability == 1.0


def test_format_scorecard_mentions_key_numbers():
    text = format_scorecard(score(RESULTS))
    assert "50.0%" in text and "logic" in text and "false alarms per clean run" in text
