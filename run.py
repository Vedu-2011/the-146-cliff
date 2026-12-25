#!/usr/bin/env python3
"""
One command reproduces every number in paper.md and every chart:

    python3 run.py

Needs Python 3.9+ and matplotlib (charts only; `--no-charts` runs with the standard library alone).
Writes outputs/*.csv, outputs/results.json and charts/*.png. Takes under a minute (first run builds the matplotlib font cache).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

from model import closed_form as cf
from model import baseline, data, sensitivity as sens, validate
from model.bill import annual_cost, flat_year, seasonal_year, to_cents
from model.rank import reveal

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs"
SETS = {"all_plans": 0, "locked_12": sens.LOCKED_TERM}  # Wattch's default set, and prices locked for the whole year
AREAS = ("houston", "dallas")
PRIMARY = ("houston", "locked_12")


def write_csv(name: str, rows: list[dict]) -> None:
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(OUT / name, "w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def round_floats(x, places: int = 6):
    """Round every float so results.json is the same on every Python version (sum() changed in 3.12)."""
    if isinstance(x, float):
        return round(x, places)
    if isinstance(x, dict):
        return {k: round_floats(v, places) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [round_floats(v, places) for v in x]
    return x


def first_plan_levels(recs: list[dict], shape: list[float], levels) -> list[int]:
    """The average-use levels (kWh a month) where no plan costs less than the first plan. Same answer as asking
    reveal() for a gap of zero, but it stops at the first cheaper plan (and tries the last one that won first)."""
    pick = data.ptc_top_pick(recs)["pricing"]
    others = [r["pricing"] for r in recs]
    out = []
    for kwh in levels:
        months = seasonal_year(kwh, shape)
        cost = annual_cost(pick, months)
        cheaper = next((i for i, p in enumerate(others) if to_cents(cost - annual_cost(p, months)) > 0), None)
        if cheaper is None:
            out.append(kwh)
        else:
            others.insert(0, others.pop(cheaper))
    return out


def pick_threshold(pick: dict) -> float | None:
    """The usage-credit threshold of the first plan (the cliff in its bill), if it has exactly one."""
    th = [c["minKwh"] for c in pick["pricing"]["credits"] if cf.REALISTIC_MIN < c["minKwh"] < cf.REALISTIC_MAX]
    return th[0] if len(th) == 1 else None


def threshold_block(area: str) -> dict:
    """No-AI threshold wording check, plus: does any month the model uses land exactly on a threshold where the
    model and the label's wording disagree? (Base year, every usage-sweep year, every season-swing year.)"""
    chk = validate.threshold_text_check("dec22", area)
    write_csv(f"credit_threshold_text_{area}.csv", chk.pop("rows"))
    years = [sens.base_months(area)] + [sens.base_months(area, amplitude=i * 1.5 / 30) for i in range(31)]
    years += [y for kwh in range(300, 3001, 25) for y in (seasonal_year(kwh, data.default_shape(area)), flat_year(kwh))]
    early = {r["meta"]["id"]: r["pricing"] for r in data.plans("dec22", area) if r["meta"]["id"] in chk["model_one_kwh_early"]}
    th = {c["minKwh"] for p in early.values() for c in p["credits"] if cf.REALISTIC_MIN < c["minKwh"] < cf.REALISTIC_MAX}
    chk["modeled_months_exactly_on_those_thresholds"] = {str(int(t)): sum(q == t for y in years for q in y) for t in sorted(th)}
    chk["base_year_months_on_a_threshold"] = sum(q in th for q in sens.base_months(area))
    chk["usage_sweep_points_that_change_under_strict_reading"] = strict_reading_effect(area, set(early))
    return chk


def strict_reading_effect(area: str, plan_ids: set) -> dict:
    """Re-run the usage sweep with the label's 'more than T' wording taken literally (credit from T+1 kWh) for the
    given plans, and list every sweep point whose result changes."""
    def strict(r: dict) -> dict:
        if r["meta"]["id"] not in plan_ids:
            return r
        credits = [{**c, "minKwh": c["minKwh"] + 1} if cf.REALISTIC_MIN < c["minKwh"] < cf.REALISTIC_MAX else c
                   for c in r["pricing"]["credits"]]
        return {**r, "pricing": {**r["pricing"], "credits": credits}}
    out = {}
    for set_name, mt in SETS.items():
        recs = sens.plan_set("dec22", area, mt)
        a = sens.usage_sweep(area, min_term=mt)
        b = sens.usage_sweep(area, min_term=mt, recs=[strict(r) for r in recs])
        out[set_name] = [{"avg_kwh": x["avg_kwh"], **{k: [x[k], y[k]] for k in x if x[k] != y[k]}}
                         for x, y in zip(a, b) if x != y]
        fa = sens.fine_usage_sweep(area, min_term=mt)
        fb = sens.fine_usage_sweep(area, min_term=mt, recs=[strict(r) for r in recs])
        out[f"every_kwh_{set_name}"] = {
            "levels_that_change": [x["avg_kwh"] for x, y in zip(fa.pop("rows"), fb.pop("rows")) if x != y],
            "first_plan_regret_min_strict": fb["first_plan_regret_min"],
            "first_plan_regret_max_strict": fb["first_plan_regret_max"],
            "chosen_at_1100_regret_max_strict": fb["chosen_at_1100_regret_max"]}
    return out


def validation_block() -> dict:
    out = {"wattch_agreement_V0": validate.wattch_agreement(ROOT / "crosscheck" / "wattch_reference.csv")}
    all_rows = []
    for area in AREAS:
        rows = validate.label_rows("dec22", area)
        all_rows += rows
        out[area] = {
            "residuals": validate.residual_summary(rows),
            "dollars_per_month_error_verified": validate.dollars_per_month_error(rows),
            "curvature_label_regex": validate.curvature_test("dec22", area, "label_regex"),
            "curvature_state_list": validate.curvature_test("dec22", area, "state_list"),
            "credit_threshold_text": threshold_block(area),
        }
    write_csv("validation_rows.csv", all_rows)
    verified = [r for r in all_rows if r["status"] == "verified"]
    out["pooled_verified_V1"] = validate.stats([r["model_unrounded"] - r["printed_ai"] for r in verified])
    out["pooled_verified_V2"] = validate.stats([r["model_unrounded"] - r["printed_regex"] for r in verified
                                                if r["printed_regex"] is not None])
    out["intervals_95"] = baseline.validation_intervals(all_rows)
    return out


def first_place_ties(recs: list[dict], rv: dict, months: list[float]) -> list[dict]:
    """Every plan whose printed 1,000 kWh price equals the first plan's. The model breaks ties by the 500 kWh
    price, then plan id; the live site's own tie order is not known, so the gap is shown for each tied plan."""
    k = rv["pick"]["meta"]["ptc"]["k1000"]
    return [{"id": r["meta"]["id"], "name": f'{r["meta"]["provider"]} — {r["meta"]["planName"]}',
             "k1000": r["meta"]["ptc"]["k1000"], "k500": r["meta"]["ptc"]["k500"], "term_months": r["pricing"]["termMonths"],
             "gap_if_it_were_the_first_plan": to_cents(annual_cost(r["pricing"], months) - rv["best_cost"])}
            for r in sorted(recs, key=lambda r: (r["meta"]["ptc"]["k500"], r["meta"]["id"])) if r["meta"]["ptc"]["k1000"] == k]


def ercot_home(area: str, recs: list[dict], th: float | None) -> dict:
    """The same comparison for a home on ERCOT's own mix for the area (more use than the 1,100 kWh base case)."""
    avg = data.ercot_average_kwh(area)
    months = sens.base_months(area, kwh=avg)
    rv = reveal(recs, months)
    return {"avg_kwh": round(avg, 4), "annual_kwh": sum(months), "months": months,
            "months_under_threshold": cf.months_under(months, th) if th else None,
            "pick_id": rv["pick"]["meta"]["id"], "pick_rank": rv["pick_rank"], "best_id": rv["best"]["meta"]["id"],
            "gap": rv["gap"]}


def weather_year_block(area: str, recs: list[dict], th: float | None) -> dict:
    """The stored season shape is the mean of three weather years (2023-25). Run each year on its own (same 1,100 kWh
    average, same home mix) to show how much one real year can move the gap."""
    def row(label, shape):
        months = seasonal_year(sens.BASE_KWH, shape)
        rv = reveal(recs, months)
        return {"weather_year": label, "months": months, "annual_kwh": sum(months),
                "months_under_threshold": cf.months_under(months, th) if th else None,
                "gap": rv["gap"], "pick_rank": rv["pick_rank"], "best_id": rv["best"]["meta"]["id"]}
    years = data.weather_years(area)
    shapes = {y: data.year_shape(area, y) for y in years}
    mean = [sum(shapes[y][m] for y in years) / len(years) for m in range(12)]
    rows = [row(str(y), shapes[y]) for y in years] + [row(f"mean {years[0]}-{str(years[-1])[2:]} (the paper)", data.default_shape(area))]
    gaps = [r["gap"] for r in rows[:-1]]
    return {"rows": rows, "gap_min": min(gaps), "gap_max": max(gaps),
            "stored_shape_vs_mean_of_years_max_abs_diff": round(max(abs(a - b) for a, b in zip(mean, data.default_shape(area))), 6)}


def home_type_block(area: str, recs: list[dict], th: float | None) -> dict:
    """Each ERCOT residential profile on its own: at the same 1,100 kWh, and at its own level (the profile's mean use
    relative to the mixed home, times 1,100). 'High winter' is ERCOT's usage class (winter use high compared with spring
    and fall, as with electric heat), not a measured heating type."""
    w = data.mix_weights(area)
    total = sum(w.values())
    out, weighted = {}, 0.0
    for prof, homes in w.items():
        shape = data.profile_shape(area, prof)
        level = sens.BASE_KWH * data.profile_level(area, prof)
        at_base, at_own = seasonal_year(sens.BASE_KWH, shape), seasonal_year(level, shape)
        g_own = reveal(recs, at_own)["gap"]
        weighted += homes / total * g_own
        band = first_plan_levels(recs, shape, range(round(sens.BASE_KWH * 0.75), round(sens.BASE_KWH * 1.25) + 1))
        out[prof] = {"share": round(homes / total, 6), "level_kwh": round(level, 2),
                     "gap_at_1100": reveal(recs, at_base)["gap"],
                     "months_under_at_1100": cf.months_under(at_base, th) if th else None,
                     "gap_at_own_level": g_own, "months_under_at_own_level": cf.months_under(at_own, th) if th else None,
                     "gap_at_900": reveal(recs, seasonal_year(900, shape))["gap"],
                     "first_kwh_from_1100_where_first_plan_is_cheapest": next((k for k in band if k >= sens.BASE_KWH), None)}
    return {"profiles": out, "gap_weighted_by_homes_at_own_levels": to_cents(weighted)}


def home_mix(area: str) -> dict:
    """How many homes are on each ERCOT residential profile behind the area's season shape (the mix weights)."""
    w = data.mix_weights(area)
    total = sum(w.values())
    return {"homes": w, "total": total, "shares": {k: round(v / total, 6) for k, v in w.items()}}


def closed_form_block(area: str, set_name: str) -> dict:
    recs = sens.plan_set("dec22", area, SETS[set_name])
    months = sens.base_months(area)
    rv = reveal(recs, months)
    th = pick_threshold(rv["pick"])
    block = {
        "plans": len(recs), "affine_plans": sum(cf.is_affine(r["pricing"]) for r in recs),
        "pick": {"id": rv["pick"]["meta"]["id"], "name": f'{rv["pick"]["meta"]["provider"]} — {rv["pick"]["meta"]["planName"]}',
                 "cost": rv["pick_cost"], "rank": rv["pick_rank"], "credit_threshold_kwh": th},
        "best": {"id": rv["best"]["meta"]["id"], "name": f'{rv["best"]["meta"]["provider"]} — {rv["best"]["meta"]["planName"]}',
                 "cost": rv["best_cost"], "term_months": rv["best"]["pricing"]["termMonths"]},
        "gap_model": rv["gap"], "median_cost": rv["median_cost"],
        "median_minus_first_plan": to_cents(rv["median_cost"] - rv["pick_cost"]),
        "home_mix": home_mix(area),
        "annual_kwh": sum(months),
        "lower_envelope": cf.lower_envelope(recs, 3600, 36000),
        "first_place_ties": first_place_ties(recs, rv, months),
        "ercot_average_home": ercot_home(area, recs, th),
        "weather_years": weather_year_block(area, recs, th),
        "home_types": home_type_block(area, recs, th),
    }
    if th is not None and cf.is_affine(rv["best"]["pricing"]):
        n_now = cf.months_under(months, th)
        block["closed_form"] = {
            "months_under_threshold": n_now,
            "gap_closed_form": round(cf.cliff_vs_affine_gap(rv["pick"]["pricing"], rv["best"]["pricing"], months), 4),
            "gap_by_months_under": [{"N": n, "extra_cost": to_cents(_gap_for_n(rv, months, th, n))} for n in range(13)],
            "crossing_amplitudes": [{"month": m, "amplitude": round(a, 4)}
                                    for m, a in cf.crossing_amplitudes(data.default_shape(area), sens.BASE_KWH, th)],
        }
        f = cf.gap_formula(rv["pick"]["pricing"], rv["best"]["pricing"])
        block["closed_form"]["gap_formula"] = {
            **{k: round(v, 6) for k, v in f.items()},
            "text": (f'gap = {f["constant"]:.2f} + {f["per_kwh"]:.6f} x U + {f["per_month_under"]:.0f} x N; first plan costs '
                     f'no more iff N <= ({-f["constant"]:.2f} - {f["per_kwh"]:.6f} x U) / {f["per_month_under"]:.0f}'),
            "cutoff_by_yearly_kwh": [{"annual_kwh": u, "first_plan_wins_if_N_at_most": math.floor(cf.max_free_months_under(f, u) + 1e-9)}
                                     for u in range(8000, 22001, 1000)],
        }
        block["closed_form"]["check_vs_full_model"] = closed_form_check(area, rv)
        free = [g["N"] for g in block["closed_form"]["gap_by_months_under"] if g["extra_cost"] <= 0]
        block["closed_form"]["first_plan_wins_if_N_at_most"] = max(free) if free else None
    return block


def closed_form_check(area: str, rv: dict, steps: int = 31, top: float = 1.5) -> dict:
    """Full model C_pick - C_best vs. the closed form, over season swings from flat (0) to 1.5x the real year."""
    pick, best = rv["pick"]["pricing"], rv["best"]["pricing"]
    th = pick_threshold(rv["pick"])
    rows = []
    for i in range(steps):
        lam = round(top * i / (steps - 1), 4)
        months = sens.base_months(area, amplitude=lam)
        full = annual_cost(pick, months) - annual_cost(best, months)
        closed = cf.cliff_vs_affine_gap(pick, best, months)
        rows.append({"amplitude": lam, "N": cf.months_under(months, th), "full_model": to_cents(full),
                     "closed_form": round(closed, 4), "diff": round(full - closed, 4)})
    write_csv(f"closed_form_check_{area}_{rv['best']['meta']['id']}.csv", rows)
    return {"points": len(rows), "max_abs_diff_dollars": max(abs(r["diff"]) for r in rows), "rows": rows}


def _gap_for_n(rv: dict, months: list[float], theta: float, n: int) -> float:
    """C_pick - C_best when the same yearly kWh U falls with exactly n months under the credit threshold."""
    credit = next(c for c in rv["pick"]["pricing"]["credits"] if c["minKwh"] == theta)["dollars"]
    base = cf.cliff_vs_affine_gap(rv["pick"]["pricing"], rv["best"]["pricing"], months)
    return base + credit * (n - cf.months_under(months, theta))


def sensitivity_block(area: str, set_name: str) -> dict:
    mt = SETS[set_name]
    tag = f"{area}_{set_name}"
    sweep = sens.usage_sweep(area, min_term=mt)
    write_csv(f"usage_sweep_{tag}.csv", sweep)
    amp = sens.amplitude_sweep(area, min_term=mt)
    rv = reveal(sens.plan_set("dec22", area, mt), sens.base_months(area))
    th = pick_threshold(rv["pick"])
    for row in amp:
        row["months_under_credit_threshold"] = cf.months_under(sens.base_months(area, amplitude=row["amplitude"]), th) if th else None
    write_csv(f"amplitude_sweep_{tag}.csv", amp)
    regret = sens.regret_under_usage_error(area, min_term=mt)
    write_csv(f"regret_{tag}.csv", regret["rows"])
    fine = sens.fine_usage_sweep(area, min_term=mt)
    write_csv(f"usage_sweep_1kwh_{tag}.csv", fine.pop("rows"))
    torn = sens.tornado(area, min_term=mt)
    write_csv(f"tornado_{tag}.csv", torn["rows"])
    shapes = sens.shape_table(area, min_term=mt)
    write_csv(f"shapes_{tag}.csv", shapes)
    jensen = sens.jensen_gap(area, min_term=mt)
    write_csv(f"flat_month_shortcut_error_{tag}.csv", jensen)
    sw = sens.switching(area, min_term=mt)
    write_csv(f"switching_{tag}.csv", sw["rows"])
    grid = sens.switching_grid(area, rv["pick"]["meta"]["id"], min_term=mt)
    write_csv(f"switching_first_plan_by_start_month_{tag}.csv", grid)
    margin = sens.energy_margin(area, min_term=mt)
    write_csv(f"energy_margin_{tag}.csv", margin)
    drift = sens.snapshot_drift(area, min_term=mt)
    write_csv(f"snapshot_drift_{tag}.csv", drift.pop("changes"))
    return {
        "usage_bands_where_first_plan_costs_nothing_extra": sens.breakeven_usage(sweep),
        "usage_bands_where_first_plan_costs_nothing_extra_every_kwh": free_bands_every_kwh(area, mt),
        "flat_year_gap_at_1100": next(r["flat_gap"] for r in sweep if r["avg_kwh"] == sens.BASE_KWH),
        "regret": regret, "tornado": torn, "shapes": shapes,
        "plans_with_flat_month_error": sum(abs(j["flat_shortcut_error"]) >= 0.01 for j in jensen),
        "largest_flat_month_error": jensen[0],
        "first_plan_flat_month_error": next(j for j in jensen if j["plan_id"] == rv["pick"]["meta"]["id"]),
        "regret_every_kwh_within_25pct": fine,
        "switching": sw["summary"],
        "switching_first_plan_by_start_month": {g["start_month"]: g["months_left_that_pay"] for g in grid},
        "energy_margin_top5": margin[:5],
        "tdu": sens.tdu_tests(area, min_term=mt), "snapshot_drift": drift,
    }


def free_bands_every_kwh(area: str, mt: int, lo: int = 300, hi: int = 3000) -> list[dict]:
    """The usage sweep steps 25 kWh; this checks every whole kWh from 300 to 3,000 and returns each unbroken run of
    levels where the first plan costs nothing extra (it is the cheapest plan)."""
    recs, shape = sens.plan_set("dec22", area, mt), data.default_shape(area)
    runs: list[dict] = []
    for k in first_plan_levels(recs, shape, range(lo, hi + 1)):
        if runs and runs[-1]["to_kwh"] == k - 1:
            runs[-1] = {**runs[-1], "to_kwh": k}
        else:
            runs.append({"from_kwh": k, "to_kwh": k})
    return runs


def headline(results: dict) -> dict:
    area, set_name = PRIMARY
    cfb = results["model"][area][set_name]
    sb = results["model"][area][set_name]["sensitivity"]
    wy = cfb["weather_years"]
    return {
        "number": cfb["gap_model"],
        "sentence": (f'A home using 1,100 kWh a month on average, with {area.title()}\'s seasons (the mean of the '
                     f'{wy["rows"][0]["weather_year"]}-{wy["rows"][-2]["weather_year"]} weather years), pays ${cfb["gap_model"]:,.2f} '
                     f'more per year on the plan with the lowest printed 1,000 kWh price (the "first plan") than on the cheapest '
                     f'plan with a 12-month price lock; with every month at 1,100 kWh (the label\'s view) the gap is '
                     f'${sb["flat_year_gap_at_1100"]:,.2f}. One weather year at a time it is '
                     + ", ".join(f'${r["gap"]:,.2f} ({r["weather_year"]})' for r in wy["rows"][:-1]) + '. '
                     f'For a home on ERCOT\'s own {area.title()} mix ({cfb["ercot_average_home"]["annual_kwh"]:,} kWh a year) '
                     f'the gap is ${cfb["ercot_average_home"]["gap"]:,.2f}.'),
        "baseline": "the plan with the lowest printed 1,000 kWh price on Power to Choose's list",
        "weather_years": {r["weather_year"]: r["gap"] for r in wy["rows"]},
        "first_plan": cfb["pick"], "cheapest": cfb["best"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-charts", action="store_true", help="skip matplotlib charts")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)

    results = {"validation": validation_block(), "model": {}}
    for area in AREAS:
        results["model"][area] = {}
        for set_name in SETS:
            block = closed_form_block(area, set_name)
            block["sensitivity"] = sensitivity_block(area, set_name)
            results["model"][area][set_name] = block
            write_csv(f"lower_envelope_{area}_{set_name}.csv", block["lower_envelope"])
            write_csv(f"weather_years_{area}_{set_name}.csv",
                      [{**{k: v for k, v in r.items() if k != "months"}, **{f"m{i + 1}": q for i, q in enumerate(r["months"])}}
                       for r in block["weather_years"]["rows"]])
    replies = baseline.read_replies()
    if replies:
        results["plain_ai_baseline"] = baseline.plain_ai_block(replies)
        write_csv("plain_ai_answers.csv", baseline.plain_ai_rows(replies))
    timed = OUT / "run_time.json"  # measured separately (warm-up, then 5 runs), copied here so every number is in one file
    if timed.exists():
        results["run_time"] = json.loads(timed.read_text(encoding="utf8"))
    results["headline"] = headline(results)
    with open(OUT / "results.json", "w", encoding="utf8") as f:
        json.dump(round_floats(results), f, indent=1, ensure_ascii=False)

    v0 = results["validation"]["wattch_agreement_V0"]
    v1 = results["validation"]["pooled_verified_V1"]
    print("V0 matches Wattch's own code:", {k: f'{x["exact_to_the_cent"]}/{x["n"]}' for k, x in v0.items()})
    print(f'V1 label averages (verified, n={v1["n"]}): MAE {v1["mae"]:.4f}¢, max {v1["max_abs"]:.3f}¢, '
          f'{100 * v1["share_within_half_step"]:.1f}% within the label\'s ±0.05¢ rounding')
    print("Headline:", results["headline"]["sentence"])
    for area in AREAS:
        wy = results["model"][area][PRIMARY[1]]["weather_years"]
        print(f"Weather years, {area.title()} ({PRIMARY[1]}, 1,100 kWh):",
              "; ".join(f'{r["weather_year"]} ${r["gap"]:,.2f} ({r["months_under_threshold"]} months under the line)'
                        for r in wy["rows"]))
        for prof, h in results["model"][area][PRIMARY[1]]["home_types"]["profiles"].items():
            print(f'  {prof}: {100 * h["share"]:.2f}% of homes, gap ${h["gap_at_1100"]:,.2f} at 1,100 kWh, '
                  f'${h["gap_at_own_level"]:,.2f} at its own {h["level_kwh"]:,.2f} kWh')

    for name, a in results.get("plain_ai_baseline", {}).get("pooled", {}).items():
        print(f'Yearly cost by {name}: {a["within_1pct"]["k"]}/{a["n"]} within 1%, {a["within_5pct"]["k"]}/{a["n"]} within 5%, '
              f'{a["no_usable_answer"]} with no usable answer, median error ${a.get("median_abs_error_dollars", float("nan")):,.2f}')

    if not args.no_charts:
        try:
            from model import charts
        except ImportError as e:
            print(f"Charts skipped: matplotlib is not installed ({e}). Install it with: python3 -m pip install matplotlib")
            return 0
        for path in charts.make_all(results, OUT, ROOT / "charts"):
            print("chart:", path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
