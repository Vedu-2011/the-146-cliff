"""
Two additions to the validation (paper.md section 4), standard library only, no network:

1. Intervals. The three printed prices on one label share the same terms, so they are not independent. The bootstrap
   resamples whole PLANS, never single points. Shares of plans get a Wilson interval.
2. Plain-AI baseline: scores the saved replies in data/plain_ai/ (see the second half of this file).

What the intervals mean: the plans are ALL the plans listed that day, not a sample, so an interval is a guide to other
labels like these. V1 still passes its 0.11-cent rule by construction.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import statistics
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Sequence

from . import data
from .bill import annual_cost, flat_year, to_cents
from .sensitivity import BASE_KWH, LOCKED_TERM, base_months, plan_set

DRAWS = 10_000
SEED = 60
Z95 = 1.959963984540054
HALF_STEP = 0.05  # cents: the label's own rounding


def wilson(k: int, n: int, z: float = Z95) -> dict:
    """95% Wilson score interval for k out of n."""
    if n == 0:
        return {"k": 0, "n": 0}
    p, zz = k / n, z * z
    mid = (p + zz / (2 * n)) / (1 + zz / n)
    half = z * math.sqrt(p * (1 - p) / n + zz / (4 * n * n)) / (1 + zz / n)
    return {"k": k, "n": n, "share": p, "low": max(0.0, mid - half), "high": min(1.0, mid + half)}


def percentile(ordered: Sequence[float], p: float) -> float:
    """Percentile of a sorted list, straight line between neighbours."""
    at = p * (len(ordered) - 1)
    lo = math.floor(at)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (at - lo)


def plan_totals(errors_by_plan: dict[str, Sequence[float]]) -> list[tuple[float, int, int]]:
    """Per plan: (sum of |error|, points within 0.05 cents, points)."""
    return [(sum(abs(e) for e in errs), sum(abs(e) <= HALF_STEP + 1e-9 for e in errs), len(errs))
            for _, errs in sorted(errors_by_plan.items()) if errs]


def bootstrap_by_plan(errors_by_plan: dict[str, Sequence[float]], draws: int = DRAWS, seed: int = SEED) -> dict:
    """95% percentile intervals for the average |error| and the share within 0.05 cents, resampling plans."""
    totals = plan_totals(errors_by_plan)
    n = len(totals)
    if n == 0:
        return {"plans": 0}
    rnd = random.Random(seed).random
    maes, shares = [], []
    for _ in range(draws):
        drawn = [totals[int(rnd() * n)] for _ in range(n)]
        points = sum(t[2] for t in drawn)
        maes.append(sum(t[0] for t in drawn) / points)
        shares.append(sum(t[1] for t in drawn) / points)
    maes.sort()
    shares.sort()
    points = sum(t[2] for t in totals)
    return {"plans": n, "points": points, "draws": draws, "seed": seed,
            "mae": sum(t[0] for t in totals) / points, "mae_low": percentile(maes, 0.025), "mae_high": percentile(maes, 0.975),
            "share_within_half_step": sum(t[1] for t in totals) / points,
            "share_low": percentile(shares, 0.025), "share_high": percentile(shares, 0.975)}


TARGETS = {"V1": "printed_ai", "V2": "printed_regex", "V3": "ptc_list"}


def validation_intervals(rows: list[dict]) -> dict:
    """rows = validate.label_rows() for both cities. Same rows and targets as the section 4 table."""
    areas = sorted({r["area"] for r in rows}, reverse=True)  # houston, dallas
    out = {"note": "all plans listed that day, so an interval is a guide to other labels like these; V1 passes its 0.11-cent "
                   "rule by construction", "by_check": {}, "plans_passed_of_read": {}}
    for name, col in TARGETS.items():
        out["by_check"][name] = {}
        for group in [*areas, "pooled"]:
            errs = defaultdict(list)
            for r in rows:
                if r["status"] == "verified" and r[col] and group in (r["area"], "pooled"):
                    errs[f'{r["area"]}:{r["plan_id"]}'].append(r["model_unrounded"] - r[col])
            out["by_check"][name][group] = bootstrap_by_plan(errs)
    for area in areas:
        read = {r["plan_id"] for r in rows if r["area"] == area}
        passed = {r["plan_id"] for r in rows if r["area"] == area and r["status"] == "verified"}
        out["plans_passed_of_read"][area] = wilson(len(passed), len(read))
    return out


# ---------- plain-AI baseline ----------
# The rules were fixed in data/plain_ai/PLAN.md before the first label was sent. The one script that asks is tools/ask_plain_ai.py.
PLAIN_DIR = data.DATA / "plain_ai"
REPLIES = PLAIN_DIR / "replies.jsonl"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December")
ANSWER = re.compile(r"ANSWER:[\s*$\\<(~≈]*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)


def build_prompt(label: str, months: Sequence[float]) -> str:
    """The one prompt: the whole label text, the 12 monthly kWh, the question. Nothing else."""
    if len(months) != 12:
        raise ValueError("need 12 months")
    lines = "\n".join(f"{name}: {kwh:g} kWh" for name, kwh in zip(MONTHS, months))
    template = (PLAIN_DIR / "prompt.txt").read_text(encoding="utf8")
    before, rest = template.split("{label}")
    middle, after = rest.split("{months}")
    return before + label + middle + lines + after


def parse_answer(text: str) -> float | None:
    """Dollars from the LAST 'ANSWER: $<number>' in the reply, or None (no usable answer)."""
    found = ANSWER.findall(text or "")
    if not found:
        return None
    value = float(found[-1].replace(",", ""))
    return value if value > 0 else None


def questions() -> list[dict]:
    """Every ranked 12-month-locked plan in both cities, Houston first, in the order of the plan files."""
    out = []
    for area in ("houston", "dallas"):
        months = base_months(area)
        for r in plan_set("dec22", area, LOCKED_TERM):
            label = data.label_text(area, r["meta"]["id"], "dec22")
            if label is None:
                continue
            prompt = build_prompt(label, months)
            out.append({"area": area, "plan_id": r["meta"]["id"], "prompt": prompt,
                        "prompt_sha256": hashlib.sha256(prompt.encode("utf8")).hexdigest()})
    return out


def read_replies(path: Path = REPLIES) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()]


def collect(todo: list[dict], ask: Callable[[str], dict], path: Path, cap: float, worst_case: float, workers: int = 4) -> dict:
    """Ask every question not yet saved in `path`, one line per reply, written the moment it arrives. A new question
    starts only if everything spent, plus the worst case of every question in flight and of this one, stays within `cap`.
    A saved reply is never asked again, whatever it says. `ask(prompt)` returns a dict with "text" and "dollars"."""
    saved = read_replies(path)
    have = {(r["area"], r["plan_id"]) for r in saved}
    state = {"spent": sum(r["dollars"] for r in saved), "in_flight": 0, "asked": 0, "stopped_at_cap": False}
    lock = threading.Lock()

    def one(q: dict) -> None:
        with lock:
            if state["spent"] + (state["in_flight"] + 1) * worst_case > cap:
                state["stopped_at_cap"] = True
                return
            state["in_flight"] += 1
        try:
            reply = ask(q["prompt"])
            row = {"area": q["area"], "plan_id": q["plan_id"], "prompt_sha256": q["prompt_sha256"], **reply}
            with lock:
                state["spent"] += reply["dollars"]
                state["asked"] += 1
                with path.open("a", encoding="utf8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
        finally:
            with lock:
                state["in_flight"] -= 1

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, [q for q in todo if (q["area"], q["plan_id"]) not in have]))
    return {k: state[k] for k in ("spent", "asked", "stopped_at_cap")}


def has_steps(pricing: dict) -> bool:
    """True if the bill is not one straight line in kWh: a usage credit, a usage fee, a second price tier or hours."""
    return bool(pricing["usageFees"] or pricing["touPeriods"] or len(pricing["energyTiers"]) > 1
                or any(c["minKwh"] > 0 or c["maxKwh"] is not None for c in pricing["credits"]))


def prints_delivery(area: str, plan_id: str, pricing: dict) -> bool:
    """True if the saved label text shows the utility's delivery charge per kWh (6.5611 cents, or $0.065611)."""
    digits = str(pricing["tduCentsPerKwh"]).replace(".", "")
    return digits in re.sub(r"[.,]", "", data.label_text(area, plan_id, "dec22") or "")


def accuracy(pairs: list[tuple[float | None, float]]) -> dict:
    """pairs = (estimate or None, model cost). A missing answer counts as a miss in both shares."""
    n = len(pairs)
    errors = [abs(e - c) for e, c in pairs if e is not None]
    out = {"n": n, "no_usable_answer": n - len(errors)}
    for name, tol in (("within_1pct", 0.01), ("within_5pct", 0.05)):
        out[name] = wilson(sum(e is not None and abs(e - c) <= tol * c + 1e-9 for e, c in pairs), n)
    if errors:
        out["median_abs_error_dollars"] = round(statistics.median(errors), 2)
        out["largest_abs_error_dollars"] = round(max(errors), 2)
        out["too_low"] = sum(e is not None and to_cents(e - c) < 0 for e, c in pairs)
    return out


def choice(recs: list[dict], estimates: dict[str, float | None], costs: dict[str, float]) -> dict:
    """The plan with the lowest estimate (ties: provider, then id, as in rank()) and what it costs over the best plan."""
    usable = [r for r in recs if estimates.get(r["meta"]["id"]) is not None]
    if not usable:
        return {"plan_id": None}
    pick = min(usable, key=lambda r: (estimates[r["meta"]["id"]], r["meta"]["provider"].lower(), r["meta"]["id"]))
    pid = pick["meta"]["id"]
    return {"plan_id": pid, "provider": pick["meta"]["provider"], "plan": pick["meta"]["planName"], "estimate": estimates[pid],
            "model_cost": costs[pid], "extra_cost_per_year": to_cents(costs[pid] - min(costs.values()))}


def plain_ai_block(replies: list[dict]) -> dict:
    """Scores the saved replies beside two simple rules: lowest advertised price, and 12 x the 1,100 kWh bill."""
    by_plan = {(r["area"], r["plan_id"]): r for r in replies}
    if len(by_plan) != len(replies):
        raise ValueError("a plan has two saved replies")
    asked = {(q["area"], q["plan_id"]): q["prompt_sha256"] for q in questions()}
    for key, r in by_plan.items():
        if asked.get(key) != r["prompt_sha256"]:
            raise ValueError(f"saved reply does not match the prompt for {key}")
    out: dict = {"asked": len(replies), "of": len(asked), "models": sorted({r["model"] for r in replies}),
                 "dollars": sum(r["dollars"] for r in replies), "input_tokens": sum(r["input_tokens"] for r in replies),
                 "output_tokens": sum(r["output_tokens"] for r in replies),
                 "median_ms_per_label": statistics.median(r["ms"] for r in replies),
                 "stop_reasons": {s: sum(r["stop_reason"] == s for r in replies) for s in sorted({r["stop_reason"] for r in replies})},
                 "areas": {}}
    pooled: dict[str, list] = defaultdict(list)
    for area in ("houston", "dallas"):
        recs, months = plan_set("dec22", area, LOCKED_TERM), base_months(area)
        costs = {r["meta"]["id"]: annual_cost(r["pricing"], months) for r in recs}
        ai = {pid: parse_answer(by_plan[area, pid]["text"]) if (area, pid) in by_plan else None for pid in costs}
        flat = {r["meta"]["id"]: annual_cost(r["pricing"], flat_year(BASE_KWH)) for r in recs}
        first = data.ptc_top_pick(recs)["meta"]["id"]
        for r in recs:
            pid = r["meta"]["id"]
            kind = "with_steps" if has_steps(r["pricing"]) else "straight_line"
            pooled["plain_ai"].append((ai[pid], costs[pid]))
            pooled["twelve_flat_months"].append((flat[pid], costs[pid]))
            pooled[f"plain_ai_{kind}"].append((ai[pid], costs[pid]))
            pooled[f"twelve_flat_months_{kind}"].append((flat[pid], costs[pid]))
        out["areas"][area] = {
            "best_cost": min(costs.values()),
            "plain_ai": {**accuracy([(ai[p], costs[p]) for p in costs]), "choice": choice(recs, ai, costs)},
            "twelve_flat_months": {**accuracy([(flat[p], costs[p]) for p in costs]), "choice": choice(recs, flat, costs)},
            "lowest_advertised_price": {"choice": {"plan_id": first, "model_cost": costs[first],
                                                   "extra_cost_per_year": to_cents(costs[first] - min(costs.values()))}},
        }
    out["pooled"] = {k: accuracy(v) for k, v in pooled.items()}
    out["after_the_fact"] = after_the_fact(replies)
    return out


def after_the_fact(replies: list[dict]) -> dict:
    """NOT in data/plain_ai/PLAN.md: added after I read the misses. Splits the same answers by whether the label prints
    the delivery charge, and counts the misses that are too low by exactly that charge (to $1)."""
    rows = plain_ai_rows(replies)
    prices = {(a, r["meta"]["id"]): r["pricing"] for a in ("houston", "dallas") for r in plan_set("dec22", a, LOCKED_TERM)}
    out: dict = {"note": "added after reading the replies, not one of the scores fixed in PLAN.md"}
    for name, flag in (("label_prints_delivery", True), ("label_leaves_it_out", False)):
        part = [r for r in rows if r["label_prints_delivery"] is flag]
        out[name] = {"plain_ai": accuracy([(r["plain_ai_answer"], r["model_cost"]) for r in part]),
                     "twelve_flat_months": accuracy([(r["twelve_flat_months"], r["model_cost"]) for r in part])}
    out["choice_if_only_labels_that_print_it"] = {}
    for area in ("houston", "dallas"):
        costs = {r["plan_id"]: r["model_cost"] for r in rows if r["area"] == area}
        said = {r["plan_id"]: r["plain_ai_answer"] for r in rows if r["area"] == area and r["label_prints_delivery"]}
        out["choice_if_only_labels_that_print_it"][area] = choice(plan_set("dec22", area, LOCKED_TERM), said, costs)
    misses = [r for r in rows if r["error"] is None or abs(r["error"]) > 0.01 * r["model_cost"]]
    out["delivery_charge_per_year"] = {}  # what most labels in that city add at this use
    for area in ("houston", "dallas"):
        usual = [to_cents(p["tduCentsPerKwh"] / 100 * sum(base_months(area)) + 12 * p["tduMonthlyDollars"])
                 for (a, _), p in prices.items() if a == area]
        out["delivery_charge_per_year"][area] = statistics.mode(usual)
    exact = 0
    for r in misses:
        p = prices[r["area"], r["plan_id"]]
        delivery = p["tduCentsPerKwh"] / 100 * sum(base_months(r["area"])) + 12 * p["tduMonthlyDollars"]
        exact += r["error"] is not None and abs(r["error"] + delivery) <= 1
    out["misses_beyond_1pct"] = len(misses)
    out["misses_too_low_by_exactly_the_delivery_charge"] = exact
    return out


def plain_ai_rows(replies: list[dict]) -> list[dict]:
    """One line per plan for outputs/plain_ai_answers.csv."""
    by_plan = {(r["area"], r["plan_id"]): r for r in replies}
    rows = []
    for area in ("houston", "dallas"):
        months = base_months(area)
        for r in plan_set("dec22", area, LOCKED_TERM):
            pid, cost = r["meta"]["id"], annual_cost(r["pricing"], months)
            said = parse_answer(by_plan[area, pid]["text"]) if (area, pid) in by_plan else None
            rows.append({"area": area, "plan_id": pid, "provider": r["meta"]["provider"], "plan": r["meta"]["planName"],
                         "has_steps": has_steps(r["pricing"]),
                         "label_prints_delivery": prints_delivery(area, pid, r["pricing"]), "model_cost": cost, "plain_ai_answer": said,
                         "error": None if said is None else to_cents(said - cost),
                         "twelve_flat_months": annual_cost(r["pricing"], flat_year(BASE_KWH))})
    return rows
