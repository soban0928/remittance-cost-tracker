"""Cost formulas (docs/MATHEMATICS.md, sections 2, 3 and 5). No input or output."""

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Cost:
    """The cost of one transfer. A value is None when its inputs are unknown."""

    principal: float | None  # C: AED converted to PKR
    outlay: float | None  # B: AED paid by the sender
    fee: float | None  # F: AED
    markup_rate: float | None  # (m - q) / m; negative if the quote beats the reference
    markup_cost: float | None  # M: AED
    total_cost: float | None  # T = F + M: AED
    cost_to_principal: float | None  # T / C, a fraction
    cost_to_outlay: float | None  # T / B, a fraction
    effective_rate: float | None  # R / B: PKR per AED paid
    recipient_amount: float | None  # R: PKR


def transfer_cost(
    amount: float,
    fee: float | None,
    fee_mode: str,
    quoted_rate: float,
    reference_rate: float | None,
) -> Cost:
    """Work out the cost of one quote.

    ``amount`` is the principal if ``fee_mode`` is "added" and the outlay if it is "deducted".
    An unknown fee or reference rate stays unknown: it is never treated as zero.
    """
    _require_positive("amount", amount)
    _require_positive("quoted_rate", quoted_rate)
    if reference_rate is not None:
        _require_positive("reference_rate", reference_rate)
    if fee is not None and not (math.isfinite(fee) and fee >= 0):
        raise ValueError(f"fee must be zero or more, got {fee}")

    principal: float | None
    outlay: float | None
    if fee_mode == "added":
        principal = amount
        outlay = None if fee is None else amount + fee
    elif fee_mode == "deducted":
        if fee is not None and fee >= amount:
            raise ValueError("a deducted fee must be smaller than the amount")
        principal = None if fee is None else amount - fee
        outlay = amount
    else:
        raise ValueError(f"fee_mode must be 'added' or 'deducted', got {fee_mode!r}")

    recipient = None if principal is None else principal * quoted_rate
    markup_rate = markup_cost = total = None
    if reference_rate is not None:
        markup_rate = (reference_rate - quoted_rate) / reference_rate
        if principal is not None:
            markup_cost = principal * markup_rate
            total = None if fee is None else fee + markup_cost
    return Cost(
        principal=principal,
        outlay=outlay,
        fee=fee,
        markup_rate=markup_rate,
        markup_cost=markup_cost,
        total_cost=total,
        cost_to_principal=_ratio(total, principal),
        cost_to_outlay=_ratio(total, outlay),
        effective_rate=_ratio(recipient, outlay),
        recipient_amount=recipient,
    )


def annual_difference(monthly_amount: float, cost_low: float, cost_high: float) -> float:
    """AED per year between two cost fractions, for 12 equal monthly transfers.

    Both fractions must use the basis of ``monthly_amount``: outlay or principal.
    """
    _require_positive("monthly_amount", monthly_amount)
    if not (math.isfinite(cost_low) and math.isfinite(cost_high)):
        raise ValueError("cost fractions must be finite")
    return 12 * monthly_amount * (cost_high - cost_low)


def annual_cost(monthly_amount: float, cost: float) -> float:
    """AED per year of one cost fraction, for 12 equal monthly transfers."""
    return annual_difference(monthly_amount, 0.0, cost)


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None:
        return None
    return numerator / denominator


def _require_positive(name: str, value: float) -> None:
    if not (math.isfinite(value) and value > 0):
        raise ValueError(f"{name} must be positive, got {value}")
