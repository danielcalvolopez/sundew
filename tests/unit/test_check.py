from collections import Counter

from qa.bench.check import CheckUnit, agreement, sample, units


def make_units(**counts):
    out, n = [], 0
    for label, count in counts.items():
        for _ in range(count):
            n += 1
            out.append(CheckUnit(n, None if label in ("found", "missed") else 0, label, "conduit", None, ()))
    return out


def row(verdict, labels):
    return {"judgment_id": 1, "app": "conduit", "bug_id": "b1", "verdict": verdict, "run_result": {"findings": []},
            "labels": [{"finding_index": i, "label": x, "matched_bug_id": None, "rationale": "r"}
                       for i, x in enumerate(labels)]}


def chk(judge, human):
    return {"judgment_id": 1, "finding_idx": None, "judge_label": judge, "human_label": human}


def test_sample_round_robins_strata_and_fills_short_ones():
    pool = make_units(found=20, missed=3, false_alarm=1, preexisting=20)
    picked = sample(pool, set(), n=12)
    assert Counter(u.judge_label for u in picked) == {"found": 4, "missed": 3, "false_alarm": 1, "preexisting": 4}


def test_sample_order_is_not_stratum_round_robin():
    pool = make_units(found=10, missed=10, preexisting=10)
    picked = sample(pool, set(), n=30, seed=0)
    assert [u.judge_label for u in picked] != ["found", "missed", "preexisting"] * 10
    assert len({u.judge_label for u in picked[:3]}) < 3 or len({u.judge_label for u in picked[3:6]}) < 3


def test_sample_skips_already_checked():
    pool = make_units(found=2)
    assert sample(pool, {(pool[0].judgment_id, None)}, n=5) == [pool[1]]


def test_planted_finding_labels_are_not_units():
    got = units([row("found", ["planted", "preexisting"])])
    assert {u.judge_label for u in got} == {"found", "preexisting"}


def test_agreement():
    checks = [chk("found", "found"), chk("found", "missed"), chk("false_alarm", "false_alarm")]
    assert agreement(checks) == {"overall": (2, 3), "found": (1, 2), "false_alarm": (1, 1)}


def test_label_session_is_blind_and_reprompts(monkeypatch):
    from qa import db
    from qa.bench.check import label_session

    saved, shown, asked = [], [], []
    monkeypatch.setattr(db, "insert_human_check", lambda c, *a: saved.append(a))

    class Conn:
        def commit(self):
            pass

    answers = iter(["", "missed", "found", "x", "preexisting"])
    pool = [CheckUnit(1, None, "found", "conduit", None, ()), CheckUnit(1, 0, "preexisting", "conduit", None, ())]
    label_session(Conn(), pool, ask=lambda q: asked.append(q) or next(answers), show=lambda *a: shown.append(a))
    assert saved == [(1, None, "found", "missed"), (1, 0, "preexisting", "preexisting")]
    text =" ".join(str(x) for x in shown + asked).lower()
    assert "judge" not in text and len(asked) == 5


def test_label_session_shows_plain_text_not_json(monkeypatch):
    from qa import db
    from qa.bench.check import label_session
    from qa.models import Finding

    monkeypatch.setattr(db, "insert_human_check", lambda c, *a: None)

    class Conn:
        def commit(self):
            pass

    f = Finding(title="Count stuck", category="logic", severity="major", flow="f3", expected="count goes up",
                actual="the count stays at 0", url="http://conduit:8080/", repro_steps=["a"], evidence="e")
    pool = [CheckUnit(1, None, "found", "conduit", "fav-count-stale", (f,)),
            CheckUnit(2, 0, "false_alarm", "conduit", None, (f,))]
    shown, answers = [], iter(["found", "false_alarm"])
    label_session(Conn(), pool, ask=lambda q: next(answers), show=shown.append)
    first, second = " ".join(shown[:shown.index("\n--- 2/2 ---")]), " ".join(shown[shown.index("\n--- 2/2 ---"):])
    assert "favourite count next to it does not change" in first and "Count stuck" in first
    assert "the count stays at 0" in first and '{"' not in first + second
    assert "clean run" in second and "Popular Tags" in second
