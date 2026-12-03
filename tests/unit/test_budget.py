from decimal import Decimal

from qa.agent.budget import Budget, LoopDetector
from qa.models import EndReason, Limits


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_step_cap():
    b = Budget(Limits(max_steps=3), clock=Clock())
    for _ in range(3):
        b.add_step()
    assert b.exceeded() == EndReason.step_cap


def test_time_cap():
    clock = Clock()
    b = Budget(Limits(max_seconds=10), clock=clock)
    clock.t = 10
    assert b.exceeded() == EndReason.time_cap


def test_cost_cap():
    b = Budget(Limits(max_cost_usd=Decimal("0.50")), clock=Clock())
    b.add_cost(Decimal("0.50"))
    assert b.exceeded() == EndReason.cost_cap


def test_order_steps_before_cost():
    b = Budget(Limits(max_steps=1, max_cost_usd=Decimal("0.10")), clock=Clock())
    b.add_step()
    b.add_cost(Decimal(1))
    assert b.exceeded() == EndReason.step_cap


def test_none_when_within():
    b = Budget(Limits(), clock=Clock())
    b.add_step()
    b.add_cost(Decimal("0.01"))
    assert b.exceeded() is None


def test_third_repeat_trips():
    d = LoopDetector()
    assert [d.record("click:e1", "h1") for _ in range(3)] == [False, False, True]


def test_non_consecutive_repeats_do_not_trip():
    # logging in again for each flow revisits the same page with the same action: that is not a loop
    d = LoopDetector()
    steps = [("navigate:login", "h1"), ("click:e2", "h2"), ("navigate:login", "h1"), ("click:e2", "h2"),
             ("navigate:login", "h1"), ("click:e2", "h2")]
    assert [d.record(a, h) for a, h in steps] == [False] * 6


def test_a_different_step_resets_the_count():
    d = LoopDetector()
    assert [d.record("click:e1", "h1") for _ in range(2)] == [False, False]
    assert d.record("click:e1", "h2") is False
    assert [d.record("click:e1", "h1") for _ in range(3)] == [False, False, True]
