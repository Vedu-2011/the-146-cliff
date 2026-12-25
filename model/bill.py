"""
The bill equations (paper.md section 2). Every input is a field read from a plan's Electricity Facts Label (EFL).

    B_p(q) = E_p(q) + F_p + t_p*q/100 + T_p + sum_i f_i*[q < b_i] + sum_j A_j/n_j - sum_k c_k*[lo_k <= q <= hi_k]

with the energy charge E_p(q) = sum_i r_i * max(0, min(q, u_{i+1}) - u_i) / 100 (blocks), or
E_p(q) = q * sum_k s_k r_k / 100 (time-of-use, at the label's assumed shares s_k).

Rounding: label averages to 0.1 cent, as the label rule (16 TAC 25.475) sets; bills half-up to cents each month, as
the earlier Wattch app does. So this file reproduces Wattch's numbers to the cent (checked in validate.py against crosscheck/wattch_reference.csv).
"""
from __future__ import annotations

import math
from typing import Sequence

CHECK_POINTS = (500, 1000, 2000)
CHECK_TOLERANCE = 0.11  # cents/kWh: one 0.1-cent rounding step either way (Wattch's pass rule)


def js_round(x: float) -> float:
    """JavaScript Math.round: half rounds toward +infinity (Python's round() rounds half to even)."""
    return math.floor(x + 0.5)


def to_cents(dollars: float) -> float:
    return js_round(dollars * 100) / 100


def energy_dollars(p: dict, kwh: float, tou_shares: Sequence[float] | None = None) -> float:
    """Energy charge E_p(q) for one month."""
    tou = p["touPeriods"]
    if tou:
        shares = tou_shares if tou_shares is not None and len(tou_shares) == len(tou) else [t["share"] for t in tou]
        total = 0.0
        for t, s in zip(tou, shares):
            total += (kwh * s * t["cents"]) / 100
        return total
    tiers = sorted(p["energyTiers"], key=lambda t: t["fromKwh"])
    total = 0.0
    for i, tier in enumerate(tiers):
        start = tier["fromKwh"]
        end = tiers[i + 1]["fromKwh"] if i + 1 < len(tiers) else math.inf
        used = max(0.0, min(kwh, end) - start)
        total += (used * tier["cents"]) / 100
    return total


def bill_lines(p: dict, kwh: float, include_conditional: bool = True, tdu: tuple[float, float] | None = None,
               tou_shares: Sequence[float] | None = None) -> list[tuple[str, float]]:
    """Every term of B_p(q), in bill order. tdu=(cents_per_kwh, dollars_per_month) overrides the label's delivery
    charges (used for the TDU-normalised variant in sensitivity.py); None = as printed on the label."""
    t_kwh, t_month = (p["tduCentsPerKwh"], p["tduMonthlyDollars"]) if tdu is None else tdu
    lines = [
        ("energy", energy_dollars(p, kwh, tou_shares)),
        ("base", p["baseChargeDollars"]),
        ("tdu_kwh", (kwh * t_kwh) / 100),
        ("tdu_month", t_month),
    ]
    for i, f in enumerate(p["usageFees"]):
        if kwh < f["belowKwh"]:
            lines.append((f"fee_{i}", f["dollars"]))
    for i, a in enumerate(p["amortizedFees"]):
        lines.append((f"amort_{i}", a["dollars"] / a["months"]))
    for i, c in enumerate(p["credits"]):
        if c["conditional"] and not include_conditional:
            continue
        if kwh >= c["minKwh"] and (c["maxKwh"] is None or kwh <= c["maxKwh"]):
            lines.append((f"credit_{i}", -c["dollars"]))
    return lines


def monthly_bill_raw(p: dict, kwh: float, **kw) -> float:
    """B_p(q) before rounding to cents."""
    total = 0.0
    for _, d in bill_lines(p, kwh, **kw):
        total += d
    return total


def monthly_bill(p: dict, kwh: float, **kw) -> float:
    """B_p(q) rounded to cents (what a bill shows)."""
    return to_cents(monthly_bill_raw(p, kwh, **kw))


def avg_cents_unrounded(p: dict, kwh: float, **kw) -> float:
    """a_p(q) = 100 * B_p(q) / q, the label's 'average price per kWh', before the label's 0.1-cent rounding."""
    return monthly_bill(p, kwh, **kw) / kwh * 100


def avg_cents(p: dict, kwh: float, **kw) -> float:
    """a_p(q) rounded the way an EFL prints it (one decimal)."""
    return js_round(avg_cents_unrounded(p, kwh, **kw) * 10) / 10


def annual_cost(p: dict, months: Sequence[float], **kw) -> float:
    """C_p(Q) = sum over the 12 months of B_p(q_m)."""
    total = 0.0
    for q in months:
        total += monthly_bill(p, q, **kw)
    return to_cents(total)


def seasonal_year(avg_kwh: float, shape: Sequence[float]) -> list[float]:
    """q_m = round(qbar * s_m): an average-usage household shaped like the area's real year."""
    return [js_round(avg_kwh * s) for s in shape]


def flat_year(kwh: float) -> list[float]:
    return [kwh] * 12


def scaled_shape(shape: Sequence[float], amplitude: float) -> list[float]:
    """s_m(lambda) = 1 + lambda*(s_m - 1): lambda=0 is a flat year, 1 the real shape, >1 a more extreme year."""
    return [1 + amplitude * (s - 1) for s in shape]
