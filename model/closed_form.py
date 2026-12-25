"""
Closed forms (paper.md section 2.3). Most plans are AFFINE over a realistic year (no credit, fee or tier threshold
between REALISTIC_MIN and REALISTIC_MAX kWh), so their monthly bill is B_p(q) = alpha_p + beta_p*q and their yearly
cost depends on the year only through total use U = sum_m q_m:   C_p = 12*alpha_p + beta_p*U.
A plan with one usage credit c at threshold theta adds -c for every month at or above theta:
    C_p = 12*alpha_p + beta_p*U - c*(12 - N_theta),   N_theta = #{m : q_m < theta}.
So the whole 'first plan (lowest printed 1,000 kWh price) vs. the cheapest plan' question depends on just two numbers: U and N_theta.
"""
from __future__ import annotations

from typing import Sequence

from .bill import annual_cost, scaled_shape, seasonal_year, to_cents

REALISTIC_MIN, REALISTIC_MAX = 200, 4000  # kWh in one month: thresholds outside this band never bind for a home


def thresholds(p: dict) -> list[float]:
    t = [x["fromKwh"] for x in p["energyTiers"] if x["fromKwh"] > 0]
    for c in p["credits"]:
        if c["minKwh"] > 0:
            t.append(c["minKwh"])
        if c["maxKwh"] is not None:
            t.append(c["maxKwh"])
    t += [f["belowKwh"] for f in p["usageFees"]]
    return [x for x in t if REALISTIC_MIN < x < REALISTIC_MAX]


def is_affine(p: dict) -> bool:
    return not thresholds(p)


def affine_coefficients(p: dict, include_conditional: bool = True) -> tuple[float, float]:
    """(alpha dollars/month, beta dollars/kWh) of a plan that is affine on the realistic band."""
    q = (REALISTIC_MIN + REALISTIC_MAX) / 2
    if p["touPeriods"]:
        beta_energy = sum(t["share"] * t["cents"] for t in p["touPeriods"]) / 100
    else:
        tiers = sorted(p["energyTiers"], key=lambda t: t["fromKwh"])
        beta_energy = [t for t in tiers if t["fromKwh"] <= q][-1]["cents"] / 100 if tiers else 0.0
        # a first block that ends below the band only adds a constant
    alpha = p["baseChargeDollars"] + p["tduMonthlyDollars"] + sum(a["dollars"] / a["months"] for a in p["amortizedFees"])
    for f in p["usageFees"]:
        if f["belowKwh"] >= REALISTIC_MAX:
            alpha += f["dollars"]
    for c in p["credits"]:
        if c["conditional"] and not include_conditional:
            continue
        if c["minKwh"] <= REALISTIC_MIN and (c["maxKwh"] is None or c["maxKwh"] >= REALISTIC_MAX):
            alpha -= c["dollars"]
    tiers = sorted(p["energyTiers"], key=lambda t: t["fromKwh"])
    if not p["touPeriods"] and len(tiers) > 1:  # constant offset from lower blocks that end below the band
        for i, t in enumerate(tiers[:-1]):
            nxt = tiers[i + 1]["fromKwh"]
            if nxt <= REALISTIC_MIN:
                alpha += (nxt - t["fromKwh"]) * (t["cents"] - beta_energy * 100) / 100
    return alpha, beta_energy + p["tduCentsPerKwh"] / 100


def lower_envelope(recs: list[dict], u_lo: float, u_hi: float, include_conditional: bool = True) -> list[dict]:
    """Cheapest affine plan as a function of yearly use U: the lower envelope of the lines 12*alpha + beta*U.
    Exact crossover points (no grid): walk from u_lo, at each step jump to the nearest line that crosses below."""
    lines = []
    for r in recs:
        if is_affine(r["pricing"]):
            a, b = affine_coefficients(r["pricing"], include_conditional)
            lines.append((12 * a, b, r))
    if not lines:
        return []
    val = lambda ln, u: ln[0] + ln[1] * u
    cur = min(lines, key=lambda ln: (val(ln, u_lo), ln[1], ln[2]["meta"]["id"]))
    u, segs = u_lo, []
    while True:
        nxt_u, nxt = u_hi, None
        for ln in lines:
            if ln[1] < cur[1] - 1e-12:  # only a flatter line can overtake as U grows
                x = (ln[0] - cur[0]) / (cur[1] - ln[1])
                if u < x < nxt_u - 1e-9:
                    nxt_u, nxt = x, ln
        segs.append({"from_annual_kwh": round(u, 1), "to_annual_kwh": round(nxt_u, 1), "plan_id": cur[2]["meta"]["id"],
                     "provider": cur[2]["meta"]["provider"], "plan": cur[2]["meta"]["planName"],
                     "fixed_per_year": round(cur[0], 2), "dollars_per_kwh": round(cur[1], 6)})
        if nxt is None:
            return segs
        cur, u = nxt, nxt_u


def months_under(months: Sequence[float], theta: float) -> int:
    return sum(1 for q in months if q < theta)


def cliff_vs_affine_gap(cliff: dict, affine: dict, months: Sequence[float]) -> float:
    """C_cliff - C_affine from the closed form (single usage credit on the cliff plan)."""
    a1, b1 = affine_coefficients({**cliff, "credits": [c for c in cliff["credits"] if c["minKwh"] <= REALISTIC_MIN]})
    a2, b2 = affine_coefficients(affine)
    U = sum(months)
    credit = [c for c in cliff["credits"] if REALISTIC_MIN < c["minKwh"] < REALISTIC_MAX and c["maxKwh"] is None]
    if len(credit) != 1:
        raise ValueError("closed form covers exactly one usage credit")
    c = credit[0]
    n = months_under(months, c["minKwh"])
    return (12 * a1 + b1 * U - c["dollars"] * (12 - n)) - (12 * a2 + b2 * U)


def gap_formula(cliff: dict, affine: dict) -> dict:
    """The gap as a plane in (U, N):  C_cliff - C_affine = constant + per_kwh*U + credit*N.
    The cliff plan costs no more than the affine plan iff  N <= (-constant - per_kwh*U) / credit."""
    a1, b1 = affine_coefficients({**cliff, "credits": [c for c in cliff["credits"] if c["minKwh"] <= REALISTIC_MIN]})
    a2, b2 = affine_coefficients(affine)
    credit = [c for c in cliff["credits"] if REALISTIC_MIN < c["minKwh"] < REALISTIC_MAX and c["maxKwh"] is None]
    if len(credit) != 1:
        raise ValueError("closed form covers exactly one usage credit")
    c = credit[0]["dollars"]
    return {"constant": 12 * (a1 - a2) - 12 * c, "per_kwh": b1 - b2, "per_month_under": c,
            "threshold_kwh": credit[0]["minKwh"]}


def max_free_months_under(formula: dict, U: float) -> float:
    """Largest N (real-valued) at which the cliff plan still costs no more than the affine plan, for yearly use U."""
    return (-formula["constant"] - formula["per_kwh"] * U) / formula["per_month_under"]


def crossing_amplitudes(shape: Sequence[float], avg_kwh: float, theta: float) -> list[tuple[int, float]]:
    """For each month with s_m < 1, the season-swing lambda at which avg*(1+lambda*(s_m-1)) drops below theta."""
    out = []
    for m, s in enumerate(shape):
        if s < 1 and avg_kwh > theta:
            out.append((m + 1, (avg_kwh - theta) / (avg_kwh * (1 - s))))
    return sorted(out, key=lambda x: x[1])
