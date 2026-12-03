from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal

from qa.bench.runner import CaseResult
from qa.models import EndReason

RELIABLE = {EndReason.finished, EndReason.step_cap, EndReason.cost_cap}


@dataclass
class Scorecard:
    detection_rate: float
    by_category: dict[str, float]
    by_difficulty: dict[str, float]
    false_alarms_per_clean_run: float
    false_alarms_per_bug_case: float
    mean_cost_usd: Decimal
    mean_duration_s: float
    reliability: float
    end_reasons: dict[str, int]
    cases: int


def _mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def _rate_by(results: list[CaseResult], key) -> dict[str, float]:
    groups = defaultdict(list)
    for r in results:
        groups[key(r)].append(bool(r.judgment.planted_found))
    return {k: _mean(v) for k, v in groups.items()}


def _false_alarms(r: CaseResult) -> int:
    return sum(label.label == "false_alarm" for label in r.judgment.findings)


def score(results: list[CaseResult]) -> Scorecard:
    bug_cases = [r for r in results if r.case.bug]
    clean = [r for r in results if not r.case.bug]
    return Scorecard(
        detection_rate=_mean(bool(r.judgment.planted_found) for r in bug_cases),
        by_category=_rate_by(bug_cases, lambda r: str(r.case.bug.category)),
        by_difficulty=_rate_by(bug_cases, lambda r: r.case.bug.difficulty),
        false_alarms_per_clean_run=_mean(_false_alarms(r) for r in clean),
        false_alarms_per_bug_case=_mean(_false_alarms(r) for r in bug_cases),
        mean_cost_usd=sum((r.run.cost_usd for r in results), Decimal(0)) / len(results) if results else Decimal(0),
        mean_duration_s=_mean(r.run.duration_s for r in results),
        reliability=_mean(r.run.end_reason in RELIABLE for r in results),
        end_reasons=dict(Counter(str(r.run.end_reason) for r in results)),
        cases=len(results),
    )


def format_scorecard(sc: Scorecard) -> str:
    rows = [
        ("cases", str(sc.cases)),
        ("detection rate", f"{sc.detection_rate:.1%}"),
        *((f"  {k}", f"{v:.1%}") for k, v in sorted(sc.by_category.items())),
        *((f"  {k}", f"{v:.1%}") for k, v in sorted(sc.by_difficulty.items())),
        ("false alarms per clean run", f"{sc.false_alarms_per_clean_run:.2f}"),
        ("false alarms per bug case", f"{sc.false_alarms_per_bug_case:.2f}"),
        ("mean cost per run", f"${sc.mean_cost_usd:.4f}"),
        ("mean duration per run", f"{sc.mean_duration_s:.0f}s"),
        ("reliability", f"{sc.reliability:.1%}"),
        ("end reasons", ", ".join(f"{k}={v}" for k, v in sorted(sc.end_reasons.items()))),
    ]
    width = max(len(k) for k, _ in rows)
    return "\n".join(f"{k.ljust(width)}  {v}" for k, v in rows)
