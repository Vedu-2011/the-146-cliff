"""
Validation (paper.md section 3). Four checks, from weakest to strongest independence from the AI reader:

V0 implementation: this Python model vs. Wattch's own TypeScript code (crosscheck/wattch_reference.csv), to the cent.
V1 label residuals: model average price a_p(q) vs. the label's printed averages at q = 500/1000/2000 kWh, using the
   printed numbers the AI read (pricing.labelAvg). Reported as continuous residuals, not just pass/fail.
V2 AI-free target A: the same printed averages pulled from the raw label text by a fixed regular expression (no AI).
V3 AI-free target B: the averages the provider filed with the state's Power to Choose list (meta.ptc), a separate
   data channel from the label PDF.
Plus K, the curvature test: for any 'fixed fee + per-kWh' bill, a500 - 3*a1000 + 2*a2000 = 0 exactly, so a printed
   |kappa| > 0.303 PROVES the label hides a credit, minimum-use fee or tier. The bound: three 0.05-cent roundings of
   the printed averages (weights 1+3+2 -> 0.30) plus the bills' own rounding to whole cents (0.5 cent / q kWh at each
   check point -> 0.001 + 3*0.0005 + 2*0.00025 = 0.003). Printed kappa is always a multiple of 0.1, so in practice
   this means |kappa| >= 0.4. Uses printed numbers only, so it checks the AI's structure reading without trusting it.
"""
from __future__ import annotations

import csv
import math
import re
from collections import defaultdict

from . import data
from .bill import CHECK_POINTS, CHECK_TOLERANCE, annual_cost, avg_cents, avg_cents_unrounded, flat_year, seasonal_year
from .rank import reveal

KAPPA_BOUND = 0.05 * (1 + 3 + 2) + 0.5 * (1 / 500 + 3 / 1000 + 2 / 2000)  # = 0.303 cents (see module docstring)
ROUNDING_HALF_STEP = 0.05

_CENT = re.compile(r"(?<![\d.$])(\d{1,2}(?:\.\d{1,4})?)\s*(?:¢|c\b|cents)", re.I)
_DEC = re.compile(r"(?<![\d.$,])(\d{1,2}\.\d{1,2})(?![\d%])")


def extract_printed_averages(text: str) -> tuple[float, float, float] | None:
    """The three residential averages printed after the first 'Average (monthly) price' heading. None when the PDF's
    text layout is too scrambled to read without a model (reported as coverage, never guessed)."""
    for m in re.finditer(r"average\s+(?:monthly\s+)?price", text, re.I):
        win = text[m.end():m.end() + 400]
        for pat in (_CENT, _DEC):
            vals = [float(x) for x in pat.findall(win)]
            if len(vals) >= 3:
                return (vals[0], vals[1], vals[2])
    return None


def stats(errors: list[float]) -> dict:
    n = len(errors)
    if n == 0:
        return {"n": 0}
    a = [abs(e) for e in errors]
    s = sorted(a)
    return {
        "n": n,
        "mean_error": sum(errors) / n,
        "mae": sum(a) / n,
        "rmse": math.sqrt(sum(e * e for e in errors) / n),
        "median_abs": s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2,
        "p95_abs": s[min(n - 1, math.ceil(0.95 * n) - 1)],
        "max_abs": s[-1],
        "share_within_half_step": sum(x <= ROUNDING_HALF_STEP + 1e-9 for x in a) / n,
        "share_within_tolerance": sum(x <= CHECK_TOLERANCE + 1e-9 for x in a) / n,
    }


def kappa(a500: float, a1000: float, a2000: float) -> float:
    return a500 - 3 * a1000 + 2 * a2000


def has_non_affine_structure(p: dict) -> bool:
    """AI-read structure that can bend the bill away from 'fixed + per-kWh' between 500 and 2000 kWh."""
    in_range = lambda k: 500 < k <= 2000
    return (len(p["energyTiers"]) > 1 and any(in_range(t["fromKwh"]) for t in p["energyTiers"])) \
        or any(in_range(c["minKwh"]) or (c["maxKwh"] is not None and 500 <= c["maxKwh"] < 2000) for c in p["credits"]) \
        or any(in_range(f["belowKwh"]) for f in p["usageFees"])


def label_rows(snapshot: str = "dec22", area: str = "houston") -> list[dict]:
    """One row per (plan, check point) with every target the model is compared against."""
    rows = []
    for r in data.plans(snapshot, area):
        p = r["pricing"]
        if not p:
            continue
        text = data.label_text(area, r["meta"]["id"], snapshot) if snapshot == "dec22" else None
        regex = extract_printed_averages(text) if text else None
        for i, q in enumerate(CHECK_POINTS):
            key = f"k{q}"
            rows.append({
                "area": area, "plan_id": r["meta"]["id"], "provider": r["meta"]["provider"], "status": r["check"]["status"],
                "rate_type": r["meta"]["rateType"], "kwh": q,
                "model_unrounded": avg_cents_unrounded(p, q), "model_rounded": avg_cents(p, q),
                "printed_ai": p["labelAvg"][key], "printed_regex": regex[i] if regex else None, "ptc_list": r["meta"]["ptc"][key],
            })
    return rows


def residual_summary(rows: list[dict]) -> dict:
    out = {}
    groups = {"all_read": rows, "verified": [x for x in rows if x["status"] == "verified"],
              "not_verified": [x for x in rows if x["status"] != "verified"]}
    for g, rs in groups.items():
        out[g] = {
            "V1_vs_label_ai_read": stats([x["model_unrounded"] - x["printed_ai"] for x in rs]),
            "V2_vs_label_regex": stats([x["model_unrounded"] - x["printed_regex"] for x in rs if x["printed_regex"] is not None]),
            "V3_vs_state_list": stats([x["model_unrounded"] - x["ptc_list"] for x in rs if x["ptc_list"]]),
            "reader_vs_regex": stats([x["printed_ai"] - x["printed_regex"] for x in rs if x["printed_regex"] is not None]),
            "plans": len({x["plan_id"] for x in rs}),
            "plans_with_regex": len({x["plan_id"] for x in rs if x["printed_regex"] is not None}),
        }
    return out


def dollars_per_month_error(rows: list[dict]) -> dict:
    """Residuals turned into money: (a_model - a_printed) * q / 100 dollars on that month's bill, verified plans."""
    e = [(x["model_unrounded"] - x["printed_ai"]) * x["kwh"] / 100 for x in rows if x["status"] == "verified"]
    return stats(e)


def curvature_test(snapshot: str = "dec22", area: str = "houston", source: str = "label_regex") -> dict:
    """Kappa on AI-free printed numbers vs. the AI reader's structure. Sound: no affine plan can exceed 0.303.
    source = "label_regex" (the label's own numbers, read by a regex; plans the regex cannot read are skipped)
           or "state_list" (the Power to Choose list's 500/1000/2000 numbers)."""
    tp = fp = fn = tn = skipped = 0
    flagged = []
    for r in data.plans(snapshot, area):
        p = r["pricing"]
        if not p or r["check"]["status"] != "verified":
            continue
        if source == "label_regex":
            text = data.label_text(area, r["meta"]["id"], snapshot)
            nums = extract_printed_averages(text) if text else None
        else:
            k = r["meta"]["ptc"]
            nums = (k["k500"], k["k1000"], k["k2000"]) if k["k500"] and k["k1000"] and k["k2000"] else None
        if nums is None:
            skipped += 1
            continue
        proved = abs(kappa(*nums)) > KAPPA_BOUND + 1e-9
        ai = has_non_affine_structure(p)
        if proved and ai: tp += 1
        elif proved and not ai: fp += 1; flagged.append(r["meta"]["id"])
        elif ai: fn += 1
        else: tn += 1
    return {"source": source, "kappa_bound": KAPPA_BOUND, "proved_and_ai_structure": tp, "proved_but_ai_simple": fp,
            "ai_structure_not_provable": fn, "both_simple": tn, "skipped_unreadable": skipped, "disagreements": flagged}


def wattch_agreement(path) -> dict:
    """V0: every number Wattch's TypeScript produced vs. this model."""
    by_area = {a: {r["meta"]["id"]: r for r in data.plans("dec22", a)} for a in data.PLAN_FILES}
    diffs = defaultdict(list)
    with open(path, newline="", encoding="utf8") as f:
        for row in csv.DictReader(f):
            kind, area, kwh = row["kind"], row["area"], float(row["usage_kwh"])
            shape = data.default_shape(area) if row["seasons"] == "seasonal" else None
            months = seasonal_year(kwh, shape) if shape else flat_year(kwh)
            if kind == "avg_cents":
                ours = avg_cents(by_area[area][row["plan_id"]]["pricing"], kwh)
            elif kind == "annual":
                ours = annual_cost(by_area[area][row["plan_id"]]["pricing"], months)
            elif kind in ("gap", "best", "headline_gap"):
                rv = reveal(data.rankable("dec22", area), months)
                ours = rv["gap"] if kind != "best" else rv["best_cost"]
                if kind == "best" and rv["best"]["meta"]["id"] != row["plan_id"]:
                    diffs["best_id_mismatch"].append(1.0)
            else:
                continue
            diffs[kind].append(abs(ours - float(row["value"])))
    return {k: {"n": len(v), "exact_to_the_cent": sum(d < 0.005 for d in v), "max_abs_diff": max(v)} for k, v in diffs.items()}


_STRICT = re.compile(r"exceed|more than|greater than|above|over|>(?!=)", re.I)
_INCLUSIVE = re.compile(r"or more|or greater|at least|or above|or higher|or equal|minimum of|≥|>=", re.I)
_PRICE_TABLE_BEFORE = re.compile(r"average\s+monthly\s+use", re.I)
_PRICE_TABLE_AFTER = re.compile(r"\s*kWh\s*[\d.]+\s*¢", re.I)


def _find_threshold_wording(text: str, n: int) -> str | None:
    """Wording next to the first mention of n kWh outside the price table: strict / inclusive / unclear, or None."""
    pat = re.compile(r"(?<![\d,.])(" + re.escape(f"{n:,}") + "|" + re.escape(str(n)) + r")(?![\d])")
    wording = None
    for m in pat.finditer(text):
        before, after = text[max(0, m.start() - 80):m.start()], text[m.end():m.end() + 30]
        if _PRICE_TABLE_BEFORE.search(before) or _PRICE_TABLE_AFTER.match(after):
            continue  # the 500/1,000/2,000 kWh price table, not the credit rule
        near = text[max(0, m.start() - 60):m.end() + 30]
        w = "inclusive" if _INCLUSIVE.search(near) else "strict" if _STRICT.search(near) else "unclear"
        if w != "unclear":
            return w
        wording = "unclear"
    return wording


def threshold_text_check(snapshot: str = "dec22", area: str = "houston") -> dict:
    """No-AI check of usage-credit thresholds. For every verified plan whose credit starts inside the realistic band:
    find the threshold in the raw label text and read the wording next to it ('more than' = strict, 'or more' =
    inclusive). Bills are in whole kWh, so 'more than T-1' means the same as 'T or more'. The bill code applies a
    credit when q >= minKwh, so it matches the label unless the label says 'more than minKwh' -- then the model gives
    the credit one kWh early, in a month of exactly minKwh kWh."""
    rows = []
    for r in data.plans(snapshot, area):
        p = r["pricing"]
        if not p or r["check"]["status"] != "verified":
            continue
        text = data.label_text(area, r["meta"]["id"], snapshot) or ""
        for c in p["credits"]:
            th = c["minKwh"]
            if not 200 < th < 4000:
                continue
            n = int(th)
            w_same, w_below = _find_threshold_wording(text, n), _find_threshold_wording(text, n - 1)
            if w_same in ("inclusive", "strict"):
                found, wording = n, w_same
            elif w_below == "strict":
                found, wording = n - 1, "strict"
            else:
                found, wording = (n if w_same else None), (w_same or "not found")
            rows.append({"plan_id": r["meta"]["id"], "threshold_kwh": th, "credit_dollars": c["dollars"],
                         "number_in_text": found, "wording": wording,
                         "same_as_model": (wording == "inclusive" and found == n) or (wording == "strict" and found == n - 1),
                         "model_one_kwh_early": wording == "strict" and found == n})
    count = lambda k, v: sum(x[k] == v for x in rows)
    return {"credits_checked": len(rows), "same_as_model": count("same_as_model", True),
            "model_one_kwh_early": [x["plan_id"] for x in rows if x["model_one_kwh_early"]],
            "unclear_or_not_found": [x["plan_id"] for x in rows if x["wording"] in ("unclear", "not found")],
            "rows": rows}
