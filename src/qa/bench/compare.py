from collections import Counter, defaultdict

from qa.bench.runner import CaseResult
from qa.bench.score import Scorecard, score

MATCH_KEYS = ("app", "split", "harness_sha", "flows_sha", "manifest_sha", "judge_model", "judge_prompt_sha")


class CompareError(Exception):
    pass


def check_comparable(a: dict, b: dict) -> None:
    if any(str(h["harness_sha"]).endswith("+dirty") for h in (a, b)):
        raise CompareError("harness_sha is dirty (uncommitted harness changes): results are not comparable")
    differing = [k for k in MATCH_KEYS if a.get(k) != b.get(k)]
    if differing:
        raise CompareError(f"passes were made by different setups, differ on: {', '.join(differing)}")


def spread(values: list[float]) -> tuple[float, float, float]:
    return sum(values) / len(values), min(values), max(values)


def per_bug(results: list[CaseResult]) -> dict[str, tuple[int, int]]:
    groups = defaultdict(list)
    for r in results:
        if r.case.bug:
            groups[r.case.bug.id].append(bool(r.judgment.planted_found))
    return {k: (sum(v), len(v)) for k, v in groups.items()}


def consistency(results: list[CaseResult]) -> float | None:
    counts = [(found, n) for found, n in per_bug(results).values() if n >= 2]
    if not counts:
        return None
    return sum(found in (0, n) for found, n in counts) / len(counts)


class _Repeat:
    """One repeat's scorecard; bug and clean metrics are None when that group is empty in this repeat."""

    def __init__(self, results: list[CaseResult]):
        self.sc: Scorecard = score(results)
        has_bug = any(r.case.bug for r in results)
        has_clean = any(not r.case.bug for r in results)
        self.detection = self.sc.detection_rate if has_bug else None
        self.per_bug_case = self.sc.false_alarms_per_bug_case if has_bug else None
        self.per_clean = self.sc.false_alarms_per_clean_run if has_clean else None


def _repeats(results: list[CaseResult]) -> list[_Repeat]:
    groups = defaultdict(list)
    for r in results:
        groups[r.case.repeat].append(r)
    return [_Repeat(groups[k]) for k in sorted(groups)]


def _present(values) -> list[float]:
    return [v for v in values if v is not None]


def _fmt(values: list[float], fmt) -> str:
    if not values:
        return "n/a"
    mean, lo, hi = spread(values)
    return f"{fmt(mean)} ({fmt(lo)}-{fmt(hi)})"


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _pct_range(values: list[float]) -> str:
    if not values:
        return "n/a"
    mean, lo, hi = spread(values)
    return f"{_pct(mean)} ({lo * 100:.0f}-{hi * 100:.0f}%)"


def _labels(passes: list[tuple[dict, list[CaseResult]]]) -> list[str]:
    names = [h.get("label") or h.get("agent", {}).get("name", "?") for h, _ in passes]
    if len(set(names)) == len(names):
        return names
    return [f"{n} [{i}]" for i, n in enumerate(names, 1)]


def format_comparison(passes: list[tuple[dict, list[CaseResult]]]) -> str:
    cards = [_repeats(results) for _, results in passes]
    rows: list[tuple[str, list[str]]] = [
        ("repeats", [str(len(c)) for c in cards]),
        ("detection rate", [_pct_range(_present(s.detection for s in c)) for c in cards]),
    ]
    for attr in ("by_category", "by_difficulty"):
        keys = sorted({k for c in cards for s in c for k in getattr(s.sc, attr)})
        rows += [(f"  {k}", [_pct_range([getattr(s.sc, attr)[k] for s in c if k in getattr(s.sc, attr)]) for c in cards])
                 for k in keys]
    rows += [
        ("false alarms per clean run", [_fmt(_present(s.per_clean for s in c), "{:.2f}".format) for c in cards]),
        ("false alarms per bug case", [_fmt(_present(s.per_bug_case for s in c), "{:.2f}".format) for c in cards]),
        ("mean cost per run", [_fmt([float(s.sc.mean_cost_usd) for s in c], "${:.4f}".format) for c in cards]),
        ("mean duration per run", [_fmt([s.sc.mean_duration_s for s in c], "{:.0f}s".format) for c in cards]),
        ("reliability", [_pct_range([s.sc.reliability for s in c]) for c in cards]),
        ("end reasons", [", ".join(f"{k}={v}" for k, v in sorted(sum((Counter(s.sc.end_reasons) for s in c), Counter()).items()))
                         for c in cards]),
        ("consistency", ["n/a" if (v := consistency(r)) is None else _pct(v) for _, r in passes]),
    ]
    bugs = [per_bug(r) for _, r in passes]
    rows += [(f"bug {k}", [f"{b[k][0]}/{b[k][1]}" if k in b else "n/a" for b in bugs])
             for k in sorted({k for b in bugs for k in b})]

    labels = _labels(passes)
    width = max(len(k) for k, _ in rows)
    widths = [max(len(label), *(len(vals[i]) for _, vals in rows)) for i, label in enumerate(labels)]
    lines = ["  ".join([" " * width, *(label.ljust(w) for label, w in zip(labels, widths))])]
    lines += ["  ".join([k.ljust(width), *(v.ljust(w) for v, w in zip(vals, widths))]) for k, vals in rows]
    return "\n".join(line.rstrip() for line in lines)
