"""Cost formulas against numbers worked out by hand in docs/MATHEMATICS.md, section 7.

Expected values are typed in. None is calculated by the code under test.
"""

import math
from random import Random

import pytest

from remitcost.costs import annual_difference, transfer_cost

approx = pytest.approx


def test_e1_fee_added():
    cost = transfer_cost(1000, 20, "added", 79.20, 80.00)
    assert cost.principal == 1000
    assert cost.outlay == 1020
    assert cost.recipient_amount == approx(79_200)
    assert cost.markup_rate == approx(0.01)
    assert cost.markup_cost == approx(10)
    assert cost.total_cost == approx(30)
    assert cost.cost_to_principal == approx(0.03)
    assert cost.cost_to_outlay == approx(0.0294117647, abs=1e-10)
    assert cost.effective_rate == approx(77.6470588235, abs=1e-9)


def test_e2_fee_deducted():
    cost = transfer_cost(1000, 20, "deducted", 79.20, 80.00)
    assert cost.principal == 980
    assert cost.outlay == 1000
    assert cost.recipient_amount == approx(77_616)
    assert cost.markup_cost == approx(9.80)
    assert cost.total_cost == approx(29.80)
    assert cost.cost_to_principal == approx(0.0304081633, abs=1e-10)
    assert cost.cost_to_outlay == approx(0.0298)
    assert cost.effective_rate == approx(77.616)


def test_e3_quote_better_than_reference_gives_a_negative_cost():
    cost = transfer_cost(1000, 0, "deducted", 80.40, 80.00)
    assert cost.markup_rate == approx(-0.005)
    assert cost.total_cost == approx(-5)
    assert cost.cost_to_principal == cost.cost_to_outlay == approx(-0.005)
    assert cost.recipient_amount == approx(80_400)


@pytest.mark.parametrize(
    ("outlay", "fee", "quoted", "total", "share"),
    [
        (200, 0, 79.2, 2, 0.01),
        (200, 15, 80, 15, 0.075),
        (2000, 0, 79.2, 20, 0.01),
        (2000, 15, 80, 15, 0.0075),
    ],
)
def test_e4_flat_fee_matters_more_on_small_amounts(outlay, fee, quoted, total, share):
    cost = transfer_cost(outlay, fee, "deducted", quoted, 80)
    assert cost.total_cost == approx(total)
    assert cost.cost_to_outlay == approx(share)


def test_e5_annual_example():
    low = transfer_cost(2000, 22, "deducted", 80.00, 80.00)
    high = transfer_cost(2000, 0, "deducted", 76.24, 80.00)
    assert (low.total_cost, high.total_cost) == (approx(22), approx(94))
    assert (low.cost_to_outlay, high.cost_to_outlay) == (approx(0.011), approx(0.047))
    assert (low.recipient_amount, high.recipient_amount) == (approx(158_240), approx(152_480))
    assert annual_difference(2000, low.cost_to_outlay, high.cost_to_outlay) == approx(864)
    assert annual_difference(2000, 0.011, 0.047) == approx(864)


def test_annual_difference_has_a_sign():
    assert annual_difference(2000, 0.047, 0.011) == approx(-864)
    assert annual_difference(2000, 0.02, 0.02) == 0


def test_unknown_fee_is_never_treated_as_zero():
    added = transfer_cost(1000, None, "added", 79.2, 80)
    assert added.principal == 1000
    assert added.recipient_amount == approx(79_200)
    assert added.markup_cost == approx(10)
    assert added.outlay is None
    assert added.total_cost is None
    assert added.effective_rate is None

    deducted = transfer_cost(1000, None, "deducted", 79.2, 80)
    assert deducted.outlay == 1000
    assert deducted.markup_rate == approx(0.01)
    assert deducted.principal is None
    assert deducted.recipient_amount is None
    assert deducted.total_cost is None


def test_unknown_reference_leaves_markup_unknown():
    cost = transfer_cost(1000, 20, "added", 79.2, None)
    assert cost.recipient_amount == approx(79_200)
    assert cost.effective_rate == approx(77.6470588235, abs=1e-9)
    assert cost.markup_rate is None
    assert cost.markup_cost is None
    assert cost.total_cost is None


@pytest.mark.parametrize(
    "arguments",
    [
        (0, 1, "added", 80, 80),
        (-5, 1, "added", 80, 80),
        (math.nan, 1, "added", 80, 80),
        (math.inf, 1, "added", 80, 80),
        (100, -1, "added", 80, 80),
        (100, math.nan, "added", 80, 80),
        (100, 1, "added", 0, 80),
        (100, 1, "added", 80, 0),
        (100, 1, "added", 80, math.inf),
        (100, 100, "deducted", 80, 80),
        (100, 101, "deducted", 80, 80),
        (100, 1, "included", 80, 80),
    ],
)
def test_invalid_inputs_are_refused(arguments):
    with pytest.raises(ValueError):
        transfer_cost(*arguments)


@pytest.mark.parametrize("arguments", [(0, 0.01, 0.02), (2000, math.nan, 0.02)])
def test_invalid_annual_inputs_are_refused(arguments):
    with pytest.raises(ValueError):
        annual_difference(*arguments)


def test_smallest_and_largest_amounts():
    tiny = transfer_cost(0.02, 0.01, "deducted", 80, 80)
    assert tiny.principal == approx(0.01)
    assert tiny.cost_to_outlay == approx(0.5)
    huge = transfer_cost(1_000_000, 0, "added", 79.999999, 80)
    assert huge.total_cost == approx(0.0125, rel=1e-6)


def test_accounting_identity_and_ordering_hold_for_many_random_quotes():
    """T equals what was paid minus the reference value of what arrived."""
    rng = Random(7)
    for _ in range(2000):
        amount = rng.uniform(50, 20_000)
        fee, quoted, reference = rng.uniform(0, 40), rng.uniform(70, 85), rng.uniform(75, 82)
        for mode in ("added", "deducted"):
            cost = transfer_cost(amount, fee, mode, quoted, reference)
            arrived = cost.recipient_amount / reference
            assert cost.total_cost == approx(cost.outlay - arrived, abs=1e-8)
            assert cost.outlay == approx(cost.principal + fee)
            assert abs(cost.cost_to_outlay) <= abs(cost.cost_to_principal)
        # With one outlay and one reference rate, paying less means receiving more.
        other = transfer_cost(amount, rng.uniform(0, 40), "deducted", quoted * 0.99, reference)
        assert (other.total_cost > cost.total_cost) == (
            other.recipient_amount < cost.recipient_amount
        )
