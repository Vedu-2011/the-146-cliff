"""
Sensitivity, robustness and breakeven (paper.md sections 4-5). Base case = Wattch's headline: Houston, Dec 22 2026
read, a home averaging 1,100 kWh a month shaped like the ERCOT Coast year (mean of 2023-25 weather years), autopay credits counted.
Every function returns plain dicts/lists so run.py can write them to CSV and the charts can read them back.
"""
from __future__ import annotations

import copy
from collections import Counter
from typing import Callable, Sequence

from . import data
from .bill import annual_cost, energy_dollars, monthly_bill, scaled_shape, seasonal_year, flat_year, to_cents
from .rank import rank, reveal

BASE_KWH = 1100
LOCKED_TERM = 12  # months: a yearly cost is only a fixed number when the price is locked for the whole year


def plan_set(snapshot: str = "dec22", area: str = "houston", min_term: int = 0) -> list[dict]:
    """min_term=0: Wattch's default set (every rankable plan). min_term=12: the horizon-consistent set used for the
    paper's decision results (a 3-month price says nothing certain about months 4-12)."""
    return [r for r in data.rankable(snapshot, area) if r["pricing"]["termMonths"] >= min_term]
USAGE_DELTAS = (-0.50, -0.25, -0.10, 0.0, 0.10, 0.25, 0.50)


def base_months(area: str = "houston", kwh: float = BASE_KWH, amplitude: float = 1.0) -> list[float]:
    return seasonal_year(kwh, scaled_shape(data.default_shape(area), amplitude))


# ---------- usage level ----------
def usage_sweep(area: str = "houston", snapshot: str = "dec22", min_term: int = 0, lo: int = 300, hi: int = 3000, step: int = 25,
                recs: list[dict] | None = None) -> list[dict]:
    recs = plan_set(snapshot, area, min_term) if recs is None else recs
    out = []
    for kwh in range(lo, hi + 1, step):
        row = {"avg_kwh": kwh}
        for label, months in (("seasonal", seasonal_year(kwh, data.default_shape(area))), ("flat", flat_year(kwh))):
            rv = reveal(recs, months)
            row[f"{label}_gap"] = rv["gap"]
            row[f"{label}_best_id"] = rv["best"]["meta"]["id"]
            row[f"{label}_best_cost"] = rv["best_cost"]
            row[f"{label}_pick_cost"] = rv["pick_cost"]
            row[f"{label}_median_cost"] = rv["median_cost"]
        out.append(row)
    return out


def fine_usage_sweep(area: str = "houston", snapshot: str = "dec22", min_term: int = 0, band: float = 0.25,
                     recs: list[dict] | None = None) -> dict:
    """Every whole kWh level within ±band of 1,100 kWh (real seasons): the first plan's regret (C_pick - C_best),
    the regret of the plan chosen at 1,100 kWh, and the first plan vs. the middle (median) plan. The 25 kWh sweep
    misses the cliff's spikes; this one does not."""
    recs = plan_set(snapshot, area, min_term) if recs is None else recs
    shape = data.default_shape(area)
    chosen_id = rank(recs, seasonal_year(BASE_KWH, shape))[0][0]["meta"]["id"]
    rows = []
    for kwh in range(round(BASE_KWH * (1 - band)), round(BASE_KWH * (1 + band)) + 1):
        rv = reveal(recs, seasonal_year(kwh, shape))
        chosen_cost = next(c for r, c in rv["ranked"] if r["meta"]["id"] == chosen_id)
        rows.append({"avg_kwh": kwh, "first_plan_regret": rv["gap"],
                     "chosen_at_1100_regret": to_cents(chosen_cost - rv["best_cost"]),
                     "median_minus_first_plan": to_cents(rv["median_cost"] - rv["pick_cost"]),
                     "best_id": rv["best"]["meta"]["id"]})
    lo = min(rows, key=lambda r: (r["first_plan_regret"], r["avg_kwh"]))
    hi = max(rows, key=lambda r: (r["first_plan_regret"], -r["avg_kwh"]))
    return {"rows": rows, "band": band, "levels": len(rows),
            "first_plan_regret_min": {"dollars": lo["first_plan_regret"], "avg_kwh": lo["avg_kwh"]},
            "first_plan_regret_max": {"dollars": hi["first_plan_regret"], "avg_kwh": hi["avg_kwh"]},
            "chosen_at_1100_regret_max": max(r["chosen_at_1100_regret"] for r in rows),
            "chosen_at_1100_regret_max_kwh": max(rows, key=lambda r: (r["chosen_at_1100_regret"], -r["avg_kwh"]))["avg_kwh"]}


def regret_under_usage_error(area: str = "houston", snapshot: str = "dec22", min_term: int = 0, deltas: Sequence[float] = USAGE_DELTAS) -> dict:
    """You pick the cheapest plan for 1,100 kWh, but your real average is 1,100*(1+d). Regret = what that plan costs
    over the real year minus the real year's cheapest plan. Compared with picking the first plan (lowest printed 1,000 kWh price), the
    median plan, and the minimax-regret plan (the one whose worst regret over all d is smallest)."""
    recs = plan_set(snapshot, area, min_term)
    shape = data.default_shape(area)
    base = rank(recs, seasonal_year(BASE_KWH, shape))
    chosen = base[0][0]
    median_plan = base[len(base) // 2][0]
    pick = data.ptc_top_pick(recs)
    cost = {}  # plan id -> list of costs per delta
    mins = []
    for d in deltas:
        months = seasonal_year(BASE_KWH * (1 + d), shape)
        ranked = rank(recs, months)
        mins.append(ranked[0][1])
        for r, c in ranked:
            cost.setdefault(r["meta"]["id"], []).append(c)
    regret = {pid: [to_cents(c - m) for c, m in zip(cs, mins)] for pid, cs in cost.items()}
    minimax_id = min(regret, key=lambda pid: (max(regret[pid]), sum(regret[pid]), pid))
    rows = []
    for i, d in enumerate(deltas):
        rows.append({"usage_change": d, "avg_kwh": BASE_KWH * (1 + d), "best_cost": mins[i],
                     "regret_chosen_at_1100": regret[chosen["meta"]["id"]][i],
                     "regret_first_plan": regret[pick["meta"]["id"]][i],
                     "regret_median_plan": regret[median_plan["meta"]["id"]][i],
                     "regret_minimax_plan": regret[minimax_id][i]})
    name = lambda pid: next(f'{r["meta"]["provider"]} — {r["meta"]["planName"]}' for r in recs if r["meta"]["id"] == pid)
    return {"rows": rows, "chosen_id": chosen["meta"]["id"], "chosen_name": name(chosen["meta"]["id"]),
            "pick_id": pick["meta"]["id"], "pick_name": name(pick["meta"]["id"]),
            "median_id": median_plan["meta"]["id"], "minimax_id": minimax_id, "minimax_name": name(minimax_id),
            "minimax_worst_regret": max(regret[minimax_id]), "chosen_worst_regret": max(regret[chosen["meta"]["id"]]),
            "pick_worst_regret": max(regret[pick["meta"]["id"]])}


# ---------- seasonal shape ----------
def amplitude_sweep(area: str = "houston", snapshot: str = "dec22", min_term: int = 0, steps: int = 31, top: float = 1.5) -> list[dict]:
    """lambda scales how far each month sits from the average: 0 = the label's flat month, 1 = the real year."""
    recs = plan_set(snapshot, area, min_term)
    out = []
    for i in range(steps):
        lam = round(top * i / (steps - 1), 4)
        rv = reveal(recs, base_months(area, amplitude=lam))
        out.append({"amplitude": lam, "gap": rv["gap"], "best_id": rv["best"]["meta"]["id"], "best_cost": rv["best_cost"],
                    "pick_cost": rv["pick_cost"], "pick_rank": rv["pick_rank"]})
    return out


def shape_table(area: str = "houston", snapshot: str = "dec22", min_term: int = 0) -> list[dict]:
    recs = plan_set(snapshot, area, min_term)
    chosen = rank(recs, base_months(area))[0][0]
    out = []
    for name, shape in data.shapes().items():
        months = seasonal_year(BASE_KWH, shape)
        rv = reveal(recs, months)
        chosen_cost = next(c for r, c in rv["ranked"] if r is chosen)
        out.append({"shape": name, "peak_to_trough": round(max(shape) / min(shape), 3), "gap": rv["gap"],
                    "pick_rank": rv["pick_rank"], "best_id": rv["best"]["meta"]["id"], "best_cost": rv["best_cost"],
                    "regret_of_base_choice": to_cents(chosen_cost - rv["best_cost"])})
    return out


def jensen_gap(area: str = "houston", snapshot: str = "dec22", min_term: int = 0) -> list[dict]:
    """Error of the label's shortcut 'yearly cost = 12 x one average month' for every plan: C(Q) - 12*B(qbar).
    Zero for any plan whose bill is affine in q over the year's range; non-zero means a cliff, credit or tier."""
    recs = plan_set(snapshot, area, min_term)
    months = base_months(area)
    out = []
    for r in recs:
        seasonal = annual_cost(r["pricing"], months)
        flat = annual_cost(r["pricing"], flat_year(BASE_KWH))
        out.append({"plan_id": r["meta"]["id"], "provider": r["meta"]["provider"], "plan": r["meta"]["planName"],
                    "annual_seasonal": seasonal, "annual_flat": flat, "flat_shortcut_error": to_cents(seasonal - flat)})
    out.sort(key=lambda x: -abs(x["flat_shortcut_error"]))
    return out


# ---------- rates ----------
def _modal_tdu(recs: list[dict]) -> tuple[float, float]:
    c = Counter((r["pricing"]["tduCentsPerKwh"], r["pricing"]["tduMonthlyDollars"]) for r in recs
                if r["pricing"]["tduCentsPerKwh"] > 0 and r["pricing"]["tduMonthlyDollars"] > 0)
    return c.most_common(1)[0][0]


def _with(recs: list[dict], fn: Callable[[dict], None]) -> list[dict]:
    """Copies of the records with fn applied to each pricing (records are never mutated)."""
    out = []
    for r in recs:
        r2 = copy.deepcopy(r)
        fn(r2["pricing"])
        out.append(r2)
    return out


def scale_tdu(recs, kwh_factor=1.0, month_factor=1.0):
    def f(p):
        p["tduCentsPerKwh"] *= kwh_factor
        p["tduMonthlyDollars"] *= month_factor
    return _with(recs, f)


def normalise_tdu(recs, tdu: tuple[float, float]):
    """Delivery is passed through at the utility's CURRENT tariff no matter what an older label printed, so a fair
    comparison prices every pass-through plan (both delivery fields printed) at one tariff."""
    def f(p):
        if p["tduCentsPerKwh"] > 0 and p["tduMonthlyDollars"] > 0:
            p["tduCentsPerKwh"], p["tduMonthlyDollars"] = tdu
    return _with(recs, f)


def scale_energy(recs, factor):
    def f(p):
        for t in p["energyTiers"]:
            t["cents"] *= factor
        for t in p["touPeriods"]:
            t["cents"] *= factor
        p["baseChargeDollars"] *= factor
    return _with(recs, f)


def tdu_tests(area: str = "houston", snapshot: str = "dec22", min_term: int = 0) -> dict:
    """Theorem check + normalisation. Adding the same delta to every pass-through plan's delivery charges shifts each
    yearly cost by the same amount (delta_kwh*sum(q)/100 + 12*delta_month), so the order cannot change."""
    recs = plan_set(snapshot, area, min_term)
    months = base_months(area)
    base = rank(recs, months)
    base_order = [r["meta"]["id"] for r, _ in base]
    passthrough = lambda r: r["pricing"]["tduCentsPerKwh"] > 0 and r["pricing"]["tduMonthlyDollars"] > 0

    def shifted(dk, dm):
        def f(p):
            if p["tduCentsPerKwh"] > 0 and p["tduMonthlyDollars"] > 0:
                p["tduCentsPerKwh"] += dk
                p["tduMonthlyDollars"] += dm
        return _with(recs, f)

    # Exact before rounding. Each yearly cost is a sum of 12 bills rounded to the cent, so two plans whose yearly
    # costs are within 12 cents can swap. The check: every pass-through plan moves by the same amount (+/- 6 cents),
    # and no pair further apart than 12 cents changes order.
    ROUNDING_SLACK = 0.12
    base_cost = {r["meta"]["id"]: c for r, c in base if passthrough(r)}
    new_cost = {r["meta"]["id"]: c for r, c in rank(shifted(0.5, 1.0), months) if passthrough(r)}
    moves = [new_cost[k] - base_cost[k] for k in base_cost]
    ids = sorted(base_cost, key=base_cost.get)
    inversions = sum(1 for i, a in enumerate(ids) for b in ids[i + 1:]
                     if base_cost[b] - base_cost[a] > ROUNDING_SLACK and new_cost[a] > new_cost[b])
    add_invariant = inversions == 0
    shift_spread = round(max(moves) - min(moves), 4)
    modal = _modal_tdu(recs)
    norm = rank(normalise_tdu(recs, modal), months)
    norm_order = [r["meta"]["id"] for r, _ in norm]
    moved = sum(1 for a, b in zip(base_order, norm_order) if a != b)
    rv_norm = reveal(normalise_tdu(recs, modal), months)
    rv_base = reveal(recs, months)
    off_modal = sum(1 for r in recs if passthrough(r) and (r["pricing"]["tduCentsPerKwh"], r["pricing"]["tduMonthlyDollars"]) != modal)
    return {"uniform_shift_keeps_order": add_invariant, "shift_spread_dollars": shift_spread,
            "inversions_beyond_rounding": inversions, "modal_tdu": modal, "plans_on_other_tdu": off_modal,
            "positions_changed_by_normalising": moved, "best_unchanged": norm_order[0] == base_order[0],
            "gap_label_tdu": rv_base["gap"], "gap_normalised_tdu": rv_norm["gap"]}


def energy_margin(area: str = "houston", snapshot: str = "dec22", min_term: int = 0, top_n: int = 10) -> list[dict]:
    """How far plan p's energy price can rise before it loses its rank to the next plan. Energy cost is linear in the
    rate, so x* = (C_next - C_p) / E_p exactly (E_p = the plan's yearly energy + base dollars)."""
    recs = plan_set(snapshot, area, min_term)
    months = base_months(area)
    ranked = rank(recs, months)
    out = []
    for i in range(min(top_n, len(ranked) - 1)):
        r, c = ranked[i]
        e = sum(energy_dollars(r["pricing"], q) + r["pricing"]["baseChargeDollars"] for q in months)
        nxt = ranked[i + 1][1]
        out.append({"rank": i + 1, "plan_id": r["meta"]["id"], "provider": r["meta"]["provider"], "plan": r["meta"]["planName"],
                    "annual": c, "next_annual": nxt, "energy_and_base_dollars": round(e, 2),
                    "rise_to_lose_rank_pct": round(100 * (nxt - c) / e, 3) if e > 0 else None})
    return out


def snapshot_drift(area: str = "houston", min_term: int = 0) -> dict:
    """Real rate changes: plans read on Nov 16 vs. the same plan ids read on Dec 22. Also: if you chose on Nov 16's
    prices, how much worse is that choice on Dec 22's prices (regret of stale data)?"""
    months = base_months(area)
    old = {r["meta"]["id"]: r for r in plan_set("nov16", area, min_term)}
    new = {r["meta"]["id"]: r for r in plan_set("dec22", area, min_term)}
    both = sorted(set(old) & set(new))
    changes = []
    for pid in both:
        po, pn = old[pid]["pricing"], new[pid]["pricing"]
        a = annual_cost(po, months)
        b = annual_cost(pn, months)
        # the same Nov 16 plan with Dec 22's delivery charges: isolates the provider's own price change
        a_tdu = annual_cost({**po, "tduCentsPerKwh": pn["tduCentsPerKwh"], "tduMonthlyDollars": pn["tduMonthlyDollars"]}, months)
        changes.append({"plan_id": pid, "provider": new[pid]["meta"]["provider"], "plan": new[pid]["meta"]["planName"],
                        "annual_nov16": a, "annual_dec22": b, "change": to_cents(b - a),
                        "delivery_part": to_cents(a_tdu - a), "own_price_part": to_cents(b - a_tdu)})
    changed = [x for x in changes if abs(x["change"]) >= 0.01]
    own = [x for x in changes if abs(x["own_price_part"]) >= 0.01]
    old_best = rank(list(old.values()), months)[0][0]
    new_rank = rank(list(new.values()), months)
    stale = next(((i + 1, c) for i, (r, c) in enumerate(new_rank) if r["meta"]["id"] == old_best["meta"]["id"]), None)
    rv_old, rv_new = reveal(list(old.values()), months), reveal(list(new.values()), months)
    return {"plans_in_both": len(both), "plans_price_changed": len(changed), "plans_own_price_changed": len(own),
            "only_nov16": len(set(old) - set(new)),
            "only_dec22": len(set(new) - set(old)), "changes": changes,
            "nov16_best_id": old_best["meta"]["id"], "nov16_best_name": f'{old_best["meta"]["provider"]} — {old_best["meta"]["planName"]}',
            "nov16_best_rank_on_dec22": stale[0] if stale else None,
            "regret_of_nov16_choice_on_dec22": to_cents(stale[1] - new_rank[0][1]) if stale else None,
            "gap_nov16": rv_old["gap"], "gap_dec22": rv_new["gap"],
            "pick_nov16": rv_old["pick"]["meta"]["id"], "pick_dec22": rv_new["pick"]["meta"]["id"]}


# ---------- tornado ----------
def tornado(area: str = "houston", min_term: int = 0) -> dict:
    """One-at-a-time sensitivity of the headline gap (first plan minus the cheapest plan, $/yr)."""
    recs = plan_set("dec22", area, min_term)
    shape = data.default_shape(area)
    months = base_months(area)
    g = lambda rs, ms, **kw: reveal(rs, ms, **kw)["gap"]
    base = g(recs, months)
    modal = _modal_tdu(recs)
    long_term = [r for r in recs if r["pricing"]["termMonths"] >= 12]
    cases = [
        ("Average use 825 / 1,375 kWh (±25%)", g(recs, seasonal_year(BASE_KWH * 0.75, shape)), g(recs, seasonal_year(BASE_KWH * 1.25, shape))),
        ("Season shape: flat label month / real year", g(recs, flat_year(BASE_KWH)), base),
        ("Season swing ×0.5 / ×1.5", g(recs, base_months(area, amplitude=0.5)), g(recs, base_months(area, amplitude=1.5))),
        ("Home type: ERCOT low-winter / high-winter profile",
         *(g(recs, seasonal_year(BASE_KWH, data.profile_shape(area, p))) for p in sorted(data.mix_weights(area), key=lambda p: "HIWR" in p))),
        ("Delivery ¢/kWh −10% / +10%", g(scale_tdu(recs, kwh_factor=0.9), months), g(scale_tdu(recs, kwh_factor=1.1), months)),
        ("Delivery $/month −10% / +10%", g(scale_tdu(recs, month_factor=0.9), months), g(scale_tdu(recs, month_factor=1.1), months)),
        ("Every plan's energy price −10% / +10%", g(scale_energy(recs, 0.9), months), g(scale_energy(recs, 1.1), months)),
        ("Autopay credits not counted / counted", g(recs, months, include_conditional=False), base),
        *([("Only prices locked 12+ months / all", g(long_term, months), base)] if min_term < LOCKED_TERM else []),
        ("Delivery normalized to one tariff / as printed", g(normalise_tdu(recs, modal), months), base),
    ]
    rows = [{"input": n, "low": lo, "high": hi, "swing": round(abs(hi - lo), 2)} for n, lo, hi in cases]
    rows.sort(key=lambda r: -r["swing"])
    return {"base_gap": base, "rows": rows}


# ---------- breakeven ----------
def _exit_fee(etf: dict, m: int) -> float:
    return etf["dollars"] * m if etf["perMonthRemaining"] else etf["dollars"]


def switch_margins(pa: dict, pb: dict, year: Sequence[float], start_month: int = 1) -> list[float]:
    """For m = 1..12 months left (counting from start_month): cumulative saving S(m) minus exit fee F(m).
    Switching from plan A to plan B pays iff the margin is > 0."""
    order = [(start_month - 1 + k) % 12 for k in range(12)]
    saves = [monthly_bill(pa, year[i]) - monthly_bill(pb, year[i]) for i in order]
    out, s = [], 0.0
    for m in range(1, 13):
        s += saves[m - 1]
        out.append(to_cents(s - _exit_fee(pa["earlyTerminationFee"], m)))
    return out


def switching(area: str = "houston", snapshot: str = "dec22", min_term: int = 0, start_month: int = 1, months_left_grid=(1, 2, 3, 6, 9, 12)) -> dict:
    """Should a household on plan A (every ranked plan, in turn) switch to the cheapest plan B now?
    Saving over the m remaining months S(m) = sum_{k<m} [B_A(q_k) - B_B(q_k)] (months from start_month on, seasonal).
    Exit fee F(m) = flat fee, or fee x m when the label charges per remaining month. Switching pays iff S(m) > F(m).
    S(m) follows the seasons, so the answer is NOT monotone in m: a plan can pay with 9 months left and not with 10.
    Every m from 1 to 12 is checked; 'not_monotone' marks plans where more months left can turn a 'yes' into a 'no'."""
    recs = plan_set(snapshot, area, min_term)
    year = base_months(area)
    best_rec = rank(recs, year)[0][0]
    pb = best_rec["pricing"]
    rows = []
    for r in recs:
        if r is best_rec:
            continue
        pa = r["pricing"]
        margins = switch_margins(pa, pb, year, start_month)
        pays = [x > 0 for x in margins]
        etf = pa["earlyTerminationFee"]
        row = {"plan_id": r["meta"]["id"], "provider": r["meta"]["provider"], "plan": r["meta"]["planName"],
               "yearly_saving": to_cents(margins[-1] + _exit_fee(etf, 12)), "etf_dollars": etf["dollars"],
               "etf_per_month": etf["perMonthRemaining"],
               "breakeven_months_left": next((m for m in range(1, 13) if pays[m - 1]), None),  # None = never within 12
               "months_left_that_pay": " ".join(str(m) for m in range(1, 13) if pays[m - 1]),
               "not_monotone": any(pays[i] and not pays[j] for i in range(12) for j in range(i + 1, 12))}
        for m in range(1, 13):
            row[f"pays_with_{m}_left"] = pays[m - 1]
        rows.append(row)
    n = len(rows)
    summary = {f"share_pays_with_{m}_left": round(sum(r[f"pays_with_{m}_left"] for r in rows) / n, 4) for m in range(1, 13)}
    flat = sorted(r["breakeven_months_left"] for r in rows if not r["etf_per_month"] and r["breakeven_months_left"] is not None)
    summary.update({"plans": n, "best_id": best_rec["meta"]["id"],
                    "never_pays_within_12": sum(r["breakeven_months_left"] is None for r in rows),
                    "plans_not_monotone": sum(r["not_monotone"] for r in rows),
                    "median_first_paying_month_flat_fee": flat[len(flat) // 2] if flat else None,
                    "start_month": start_month})
    return {"summary": summary, "rows": rows}


def switching_grid(area: str, plan_id: str, min_term: int = 0, snapshot: str = "dec22") -> list[dict]:
    """One plan A vs. the cheapest plan: margin S(m) - F(m) for every start month x months left (12 x 12)."""
    recs = plan_set(snapshot, area, min_term)
    year = base_months(area)
    pb = rank(recs, year)[0][0]["pricing"]
    pa = next(r for r in recs if r["meta"]["id"] == plan_id)["pricing"]
    out = []
    for start in range(1, 13):
        row = {"start_month": start}
        row.update({f"m{m}": x for m, x in enumerate(switch_margins(pa, pb, year, start), start=1)})
        row["months_left_that_pay"] = " ".join(str(m) for m in range(1, 13) if row[f"m{m}"] > 0)
        out.append(row)
    return out


def breakeven_usage(sweep: list[dict], key: str = "seasonal_gap", threshold: float = 0.0) -> list[dict]:
    """Usage bands where picking the first plan costs nothing extra (gap <= threshold)."""
    bands, cur = [], None
    for row in sweep:
        free = row[key] <= threshold + 1e-9
        if free and cur is None:
            cur = {"from_kwh": row["avg_kwh"], "to_kwh": row["avg_kwh"]}
        elif free:
            cur["to_kwh"] = row["avg_kwh"]
        elif cur is not None:
            bands.append(cur)
            cur = None
    if cur is not None:
        bands.append(cur)
    return bands
