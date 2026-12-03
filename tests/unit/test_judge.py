import pytest

from qa.bench.judge import JUDGE_EFFORT, JUDGE_MODEL, FindingLabel, JudgeError, Judgment, judge_case
from qa.models import Bug, Finding
from tests.fakes import FakeAnthropic

BUG = Bug(id="fav-count-stale", flag="fav-count-stale", category="logic", difficulty="main_path", location="x",
          trigger="Click favourite", symptom="The favourite count does not change", reached_by="f3", split="dev")
PRE = Bug(id="pre-1", flag="pre-1", category="layout", difficulty="main_path", location="x", trigger="t",
          symptom="Footer overlaps text", reached_by="f1", split="dev", kind="preexisting", viewport="mobile")
FINDINGS = [
    Finding(title="Count stuck", category="logic", severity="major", flow="f3", expected="count 1", actual="count 0",
            url="/a", repro_steps=["favourite"], evidence="(0)"),
    Finding(title="Slow page", category="state", severity="minor", flow="f2", expected="fast", actual="slow",
            url="/b", repro_steps=["open"], evidence="spinner"),
]


def label(i, kind, bug=None):
    return FindingLabel(finding_index=i, label=kind, matched_bug_id=bug, rationale="r")


def test_no_findings_skips_model():
    client = FakeAnthropic()
    assert judge_case(client, [], BUG, []) == Judgment(planted_found=False, planted_finding_index=None, findings=[])
    assert judge_case(client, [], None, []).planted_found is None
    assert client.calls == []


def test_found_bug_case():
    good = Judgment(planted_found=True, planted_finding_index=0,
                    findings=[label(0, "planted", BUG.id), label(1, "false_alarm")])
    assert judge_case(FakeAnthropic(parsed=[good]), FINDINGS, BUG, [PRE]) == good


def test_clean_case_rejects_planted_label():
    bad = Judgment(planted_found=None, planted_finding_index=None,
                   findings=[label(0, "planted", "x"), label(1, "false_alarm")])
    client = FakeAnthropic(parsed=[bad, bad])
    with pytest.raises(JudgeError):
        judge_case(client, FINDINGS, None, [])
    assert len(client.calls) == 2


def test_missing_label_retries_then_succeeds():
    missing = Judgment(planted_found=True, planted_finding_index=0, findings=[label(0, "planted", BUG.id)])
    good = Judgment(planted_found=True, planted_finding_index=0,
                    findings=[label(0, "planted", BUG.id), label(1, "false_alarm")])
    client = FakeAnthropic(parsed=[missing, good])
    assert judge_case(client, FINDINGS, BUG, []) == good
    assert len(client.calls) == 2


def test_planted_found_must_match_labels():
    bad = Judgment(planted_found=True, planted_finding_index=None,
                   findings=[label(0, "false_alarm"), label(1, "false_alarm")])
    with pytest.raises(JudgeError):
        judge_case(FakeAnthropic(parsed=[bad, bad]), FINDINGS, BUG, [])


def test_clean_case_planted_fields_forced_none():
    ok = Judgment(planted_found=False, planted_finding_index=None,
                  findings=[label(0, "false_alarm"), label(1, "preexisting", "pre-1")])
    result = judge_case(FakeAnthropic(parsed=[ok]), FINDINGS, None, [PRE])
    assert result.planted_found is None


def test_prompt_includes_symptom_and_numbered_findings():
    good = Judgment(planted_found=False, planted_finding_index=None,
                    findings=[label(0, "false_alarm"), label(1, "false_alarm")])
    client = FakeAnthropic(parsed=[good])
    judge_case(client, FINDINGS, BUG, [PRE])
    text = str(client.calls[0]["messages"])
    assert BUG.symptom in text and PRE.symptom in text
    assert '"index": 0' in text and '"index": 1' in text


def test_request_uses_pinned_model_and_effort():
    good = Judgment(planted_found=False, planted_finding_index=None,
                    findings=[label(0, "false_alarm"), label(1, "false_alarm")])
    client = FakeAnthropic(parsed=[good])
    judge_case(client, FINDINGS, BUG, [])
    call = client.calls[0]
    assert call["model"] == JUDGE_MODEL == "claude-sonnet-5-5"
    assert call["output_config"] == {"effort": JUDGE_EFFORT}
    assert call["output_format"] is Judgment


def test_unparsed_reply_is_retried():
    good = Judgment(planted_found=False, planted_finding_index=None,
                    findings=[label(0, "false_alarm"), label(1, "false_alarm")])
    client = FakeAnthropic(parsed=[None, good])
    assert judge_case(client, FINDINGS, BUG, []) == good
    assert len(client.calls) == 2


def test_two_unparsed_replies_raise_judge_error():
    with pytest.raises(JudgeError):
        judge_case(FakeAnthropic(parsed=[None, None]), FINDINGS, BUG, [])
