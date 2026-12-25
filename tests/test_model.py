"""Run: python3 -m unittest discover -s tests -v   (standard library only)."""
from __future__ import annotations

import copy
import random
import tempfile
import unittest
from pathlib import Path

from model import closed_form as cf
from model import baseline, data, sensitivity as sens, validate
from model.bill import annual_cost, avg_cents, js_round, monthly_bill, monthly_bill_raw, seasonal_year
from model.rank import reveal

ROOT = Path(__file__).resolve().parent.parent


def toy_plan(**over) -> dict:
    """A made-up plan with every kind of term, so each line of the bill equation is exercised."""
    p = {
        "baseChargeDollars": 9.95,
        "energyTiers": [{"fromKwh": 0, "cents": 10.0}, {"fromKwh": 1000, "cents": 12.0}],
        "tduCentsPerKwh": 5.0, "tduMonthlyDollars": 4.90,
        "credits": [{"minKwh": 1000, "maxKwh": None, "dollars": 50.0, "label": "usage credit", "conditional": False}],
        "usageFees": [{"belowKwh": 500, "dollars": 9.95, "label": "minimum use fee"}],
        "amortizedFees": [], "touPeriods": [], "termMonths": 12,
        "earlyTerminationFee": {"dollars": 150, "perMonthRemaining": False},
        "labelAvg": {"k500": 0, "k1000": 0, "k2000": 0}, "notes": [],
    }
    p.update(over)
    return p


class BillEquation(unittest.TestCase):
    def test_js_round_is_half_up(self):
        self.assertEqual([js_round(x) for x in (0.5, 1.5, 2.5, -0.5, -1.5)], [1, 2, 3, 0, -1])

    def test_hand_computed_bills(self):
        p = toy_plan()
        # 1,200 kWh: energy 1000*10c + 200*12c = $124; base 9.95; delivery 60 + 4.90; credit -50
        self.assertAlmostEqual(monthly_bill(p, 1200), 148.85, places=9)
        # 400 kWh: energy $40; base 9.95; delivery 20 + 4.90; minimum-use fee 9.95; no credit
        self.assertAlmostEqual(monthly_bill(p, 400), 84.80, places=9)
        # cliff: 999 kWh gets no credit, 1,000 kWh does
        self.assertAlmostEqual(monthly_bill(p, 1000) - monthly_bill(p, 999), 0.10 + 0.05 - 50.0, places=9)
        self.assertAlmostEqual(avg_cents(p, 1200), 12.4)

    def test_amortized_fee_and_conditional_credit(self):
        p = toy_plan(credits=[{"minKwh": 0, "maxKwh": None, "dollars": 5.0, "label": "autopay", "conditional": True}],
                     usageFees=[], amortizedFees=[{"dollars": 60.0, "months": 12, "label": "membership"}])
        with_credit = monthly_bill_raw(p, 800)
        without = monthly_bill_raw(p, 800, include_conditional=False)
        self.assertAlmostEqual(without - with_credit, 5.0)
        self.assertAlmostEqual(with_credit, 80 + 9.95 + 40 + 4.90 + 5.0 - 5.0)

    def test_time_of_use_uses_label_shares(self):
        p = toy_plan(energyTiers=[], credits=[], usageFees=[],
                     touPeriods=[{"name": "day", "cents": 20.0, "share": 0.6}, {"name": "night", "cents": 0.0, "share": 0.4}])
        self.assertAlmostEqual(monthly_bill_raw(p, 1000), 0.6 * 1000 * 0.20 + 9.95 + 50 + 4.90)


class MatchesWattch(unittest.TestCase):
    def test_every_wattch_number_reproduced_to_the_cent(self):
        res = validate.wattch_agreement(ROOT / "crosscheck" / "wattch_reference.csv")
        self.assertGreater(sum(v["n"] for v in res.values()), 4000)
        for kind, v in res.items():
            self.assertEqual(v["exact_to_the_cent"], v["n"], kind)

    def test_headlines(self):
        h = reveal(data.rankable("dec22", "houston"), sens.base_months("houston"))
        self.assertEqual((h["gap"], h["pick_rank"], h["n"]), (372.08, 69, 142))
        d = reveal(data.rankable("dec22", "dallas"), sens.base_months("dallas"))
        self.assertEqual((d["gap"], d["pick_rank"]), (529.93, 105))
        locked = reveal(sens.plan_set("dec22", "houston", 12), sens.base_months("houston"))
        self.assertEqual((locked["gap"], locked["best"]["meta"]["id"]), (146.21, "39763"))

    def test_rank_count_and_first_plan_match_wattch_file(self):
        import csv
        with open(ROOT / "crosscheck" / "wattch_reference.csv", encoding="utf8") as f:
            ref = {(r["kind"], r["area"]): r for r in csv.DictReader(f)}
        for area in ("houston", "dallas"):
            h = reveal(data.rankable("dec22", area), sens.base_months(area))
            self.assertEqual(h["pick_rank"], int(ref[("headline_pick_rank", area)]["value"]), area)
            self.assertEqual(h["n"], int(ref[("headline_ranked_count", area)]["value"]), area)
            self.assertEqual(h["pick"]["meta"]["id"], ref[("ptc_top", area)]["plan_id"], area)
            self.assertEqual(data.ptc_top_pick(data.rankable("dec22", area))["meta"]["id"],
                             ref[("ptc_top", area)]["plan_id"], area)


class LabelValidation(unittest.TestCase):
    def test_verified_plans_within_one_rounding_step(self):
        for area in ("houston", "dallas"):
            rows = [r for r in validate.label_rows("dec22", area) if r["status"] == "verified"]
            worst = max(abs(r["model_unrounded"] - r["printed_ai"]) for r in rows)
            self.assertLessEqual(worst, 0.11, area)

    def test_regex_reader(self):
        text = "Average Monthly Use 500 kWh 1000 kWh 2000 kWh Average price per kWh 14.2¢ 12.9¢ 12.3¢ Energy Charge"
        self.assertEqual(validate.extract_printed_averages(text), (14.2, 12.9, 12.3))
        self.assertIsNone(validate.extract_printed_averages("nothing to read here"))

    def test_kappa_is_zero_for_affine_bills_and_bounded_after_rounding(self):
        for r in sens.plan_set("dec22", "houston"):
            p = r["pricing"]
            if not cf.is_affine(p):
                continue
            exact = validate.kappa(*(100 * monthly_bill_raw(p, q) / q for q in (500, 1000, 2000)))
            rounded = validate.kappa(*(avg_cents(p, q) for q in (500, 1000, 2000)))
            self.assertAlmostEqual(exact, 0.0, places=9)
            self.assertLessEqual(abs(rounded), validate.KAPPA_BOUND + 1e-9)


class ClosedForms(unittest.TestCase):
    def test_affine_coefficients_reproduce_every_affine_bill(self):
        for area in ("houston", "dallas"):
            for r in sens.plan_set("dec22", area):
                p = r["pricing"]
                if cf.is_affine(p):
                    a, b = cf.affine_coefficients(p)
                    for q in (250, 999, 1000, 1100, 2500, 3900):
                        self.assertAlmostEqual(a + b * q, monthly_bill_raw(p, q), places=6)

    def test_cliff_closed_form_matches_full_model_on_every_season_swing(self):
        for area in ("houston", "dallas"):
            for mt in (0, 12):
                rv = reveal(sens.plan_set("dec22", area, mt), sens.base_months(area))
                for i in range(31):
                    months = sens.base_months(area, amplitude=i * 0.05)
                    full = annual_cost(rv["pick"]["pricing"], months) - annual_cost(rv["best"]["pricing"], months)
                    closed = cf.cliff_vs_affine_gap(rv["pick"]["pricing"], rv["best"]["pricing"], months)
                    self.assertLess(abs(full - closed), 0.07)  # 12 monthly bills, each rounded to the cent

    def test_lower_envelope_is_the_minimum(self):
        recs = sens.plan_set("dec22", "houston", 12)
        lines = [(r["meta"]["id"], *cf.affine_coefficients(r["pricing"])) for r in recs if cf.is_affine(r["pricing"])]
        segs = cf.lower_envelope(recs, 3600, 36000)
        rng = random.Random(7)
        for _ in range(300):
            u = rng.uniform(3600, 36000)
            seg = next(s for s in segs if s["from_annual_kwh"] - 0.1 <= u <= s["to_annual_kwh"] + 0.1)
            best = min(12 * a + b * u for _, a, b in lines)
            mine = next(12 * a + b * u for pid, a, b in lines if pid == seg["plan_id"])
            self.assertAlmostEqual(mine, best, delta=0.02)


class Sensitivity(unittest.TestCase):
    def test_uniform_delivery_shift_keeps_order(self):
        for area in ("houston", "dallas"):
            t = sens.tdu_tests(area)
            self.assertTrue(t["uniform_shift_keeps_order"], area)
            self.assertLessEqual(t["shift_spread_dollars"], 0.12, area)

    def test_scenarios_never_mutate_the_data(self):
        recs = sens.plan_set("dec22", "houston")
        before = copy.deepcopy(recs)
        sens.scale_energy(recs, 1.1)
        sens.normalise_tdu(recs, (1.0, 1.0))
        self.assertEqual(recs, before)

    def test_flat_label_month_hides_the_gap(self):
        sweep = sens.usage_sweep("houston", min_term=12, lo=1100, hi=1100)
        self.assertEqual(sweep[0]["flat_gap"], 0.0)
        self.assertEqual(sweep[0]["seasonal_gap"], 146.21)


class ReviewFixes(unittest.TestCase):
    """Checks added after the independent review (Dec 23)."""

    def _houston_locked(self):
        recs = sens.plan_set("dec22", "houston", sens.LOCKED_TERM)
        return recs, reveal(recs, sens.base_months("houston"))

    def test_switching_is_not_monotone_for_the_first_plan_from_january(self):
        recs, rv = self._houston_locked()
        m = sens.switch_margins(rv["pick"]["pricing"], rv["best"]["pricing"], sens.base_months("houston"), 1)
        pays = [k for k in range(1, 13) if m[k - 1] > 0]
        self.assertEqual(pays, [2, 3, 4, 5, 6, 7, 8, 9, 11, 12])  # pays with 9 months left, not with 10
        self.assertEqual(m[9], round(46.32 - 75, 2))
        self.assertEqual(m[11], round(146.21 - 75, 2))

    def test_general_cutoff_formula_matches_full_model_at_other_usage(self):
        recs, rv = self._houston_locked()
        f = cf.gap_formula(rv["pick"]["pricing"], rv["best"]["pricing"])
        for avg, gap in ((1100, 146.21), (1450, 181.46)):
            months = sens.base_months("houston", kwh=avg)
            full = annual_cost(rv["pick"]["pricing"], months) - annual_cost(rv["best"]["pricing"], months)
            closed = f["constant"] + f["per_kwh"] * sum(months) + f["per_month_under"] * cf.months_under(months, 999)
            self.assertAlmostEqual(full, gap, places=2)
            self.assertAlmostEqual(closed, gap, places=2)
        # N = 4 is NOT always enough: at avg 1,450 kWh only 4 months are under 999, yet the first plan costs more
        self.assertEqual(cf.months_under(sens.base_months("houston", kwh=1450), 999), 4)
        self.assertLess(cf.max_free_months_under(f, 17400), 4)

    def test_kappa_bound_covers_cent_rounding_of_bills(self):
        self.assertAlmostEqual(validate.KAPPA_BOUND, 0.303, places=9)

    def test_no_base_month_sits_on_a_credit_threshold(self):
        for area in ("houston", "dallas"):
            months = set(sens.base_months(area))
            for r in data.plans("dec22", area):
                for c in (r["pricing"] or {}).get("credits", []):
                    self.assertNotIn(c["minKwh"], months, (area, r["meta"]["id"]))

    def test_threshold_wording_check_flags_the_first_plan(self):
        chk = validate.threshold_text_check("dec22", "houston")
        self.assertIn("36372", chk["model_one_kwh_early"])  # label: "exceeds 999 kWh"; model: 999 or more
        self.assertEqual(chk["unclear_or_not_found"], [])

    def test_drift_separates_delivery_from_own_price(self):
        d = sens.snapshot_drift("houston", sens.LOCKED_TERM)
        self.assertEqual((d["plans_in_both"], d["plans_price_changed"], d["plans_own_price_changed"]), (78, 71, 62))


class JudgeReadFixes(unittest.TestCase):
    """Numbers added after the judge read (Dec 23): every whole kWh within ±25%, the home mix, the middle plan."""

    def test_first_plan_regret_range_at_every_whole_kwh(self):
        fine = sens.fine_usage_sweep("houston", min_term=sens.LOCKED_TERM)
        self.assertEqual(fine["levels"], 551)
        self.assertEqual(fine["first_plan_regret_min"], {"dollars": 68.02, "avg_kwh": 1004})
        self.assertEqual(fine["first_plan_regret_max"], {"dollars": 292.14, "avg_kwh": 1279})
        self.assertEqual(fine["chosen_at_1100_regret_max"], 9.72)
        base = next(r for r in fine["rows"] if r["avg_kwh"] == sens.BASE_KWH)
        self.assertEqual((base["first_plan_regret"], base["median_minus_first_plan"]), (146.21, 58.82))

    def test_every_kwh_range_under_the_labels_strict_wording(self):
        """Labels that say 'more than T kWh' read literally (credit from T+1): 5 of 551 levels move, the range shifts by
        under $2, and the plan chosen at 1,100 kWh still never loses more than $9.72."""
        early = set(validate.threshold_text_check("dec22", "houston")["model_one_kwh_early"])

        def strict(r):
            if r["meta"]["id"] not in early:
                return r
            credits = [{**c, "minKwh": c["minKwh"] + 1} if cf.REALISTIC_MIN < c["minKwh"] < cf.REALISTIC_MAX else c
                       for c in r["pricing"]["credits"]]
            return {**r, "pricing": {**r["pricing"], "credits": credits}}

        recs = [strict(r) for r in sens.plan_set("dec22", "houston", sens.LOCKED_TERM)]
        fine = sens.fine_usage_sweep("houston", min_term=sens.LOCKED_TERM, recs=recs)
        self.assertEqual(fine["first_plan_regret_min"], {"dollars": 68.95, "avg_kwh": 1005})
        self.assertEqual(fine["first_plan_regret_max"], {"dollars": 293.83, "avg_kwh": 1281})
        self.assertEqual(fine["chosen_at_1100_regret_max"], 9.72)

    def test_low_winter_homes_carry_the_headline(self):
        w = data.mix_weights("houston")
        self.assertEqual(w, {"RESLOWR_COAST": 1868817, "RESHIWR_COAST": 650559})
        self.assertEqual(round(100 * w["RESLOWR_COAST"] / sum(w.values())), 74)
        shapes = {r["shape"]: r["gap"] for r in sens.shape_table("houston", min_term=sens.LOCKED_TERM)}
        self.assertEqual((shapes["houston_ercot_mix"], shapes["houston_high_winter"]), (146.21, 21.29))

    def test_first_plan_flat_month_error(self):
        j = {r["plan_id"]: r["flat_shortcut_error"] for r in sens.jensen_gap("houston", min_term=sens.LOCKED_TERM)}
        self.assertEqual(j["36372"], 749.84)
        self.assertEqual(sum(abs(v) < 1 for k, v in j.items() if k != "36372"), 85)


class FullCheckFixes(unittest.TestCase):
    """Job 050: one weather year at a time, each ERCOT home profile on its own, and where the 'never more than' holds."""

    @classmethod
    def setUpClass(cls):
        import run
        cls.rp = run
        cls.recs = {a: sens.plan_set("dec22", a, sens.LOCKED_TERM) for a in ("houston", "dallas")}
        cls.th = {a: run.pick_threshold(data.ptc_top_pick(r)) for a, r in cls.recs.items()}

    def test_stored_shape_is_the_mean_of_the_three_weather_years(self):
        for area in ("houston", "dallas"):
            self.assertEqual(data.weather_years(area), [2023, 2024, 2025])
            wy = self.rp.weather_year_block(area, self.recs[area], self.th[area])
            self.assertLess(wy["stored_shape_vs_mean_of_years_max_abs_diff"], 1e-4)
            for y in data.weather_years(area):
                self.assertAlmostEqual(sum(data.year_shape(area, y)) / 12, 1.0, places=9)

    def test_one_weather_year_at_a_time(self):
        gaps = {a: {r["weather_year"]: r["gap"] for r in self.rp.weather_year_block(a, self.recs[a], self.th[a])["rows"]}
                for a in ("houston", "dallas")}
        self.assertEqual([gaps["houston"][y] for y in ("2023", "2024", "2025")], [271.34, 146.27, 146.35])
        self.assertEqual([gaps["dallas"][y] for y in ("2023", "2024", "2025")], [253.58, 128.65, 3.72])
        self.assertIn(146.21, gaps["houston"].values())
        self.assertIn(253.85, gaps["dallas"].values())

    def test_each_home_profile_on_its_own(self):
        h = self.rp.home_type_block("houston", self.recs["houston"], self.th["houston"])
        lo, hi = h["profiles"]["RESLOWR_COAST"], h["profiles"]["RESHIWR_COAST"]
        self.assertEqual((lo["gap_at_1100"], hi["gap_at_1100"]), (146.30, 21.29))
        self.assertEqual((lo["gap_at_own_level"], hi["gap_at_own_level"]), (160.60, 104.93))
        self.assertEqual(hi["months_under_at_1100"], lo["months_under_at_1100"] - 1)
        self.assertEqual(h["gap_weighted_by_homes_at_own_levels"], 146.22)

    def test_free_band_checked_at_every_kwh(self):
        self.assertEqual(self.rp.free_bands_every_kwh("houston", sens.LOCKED_TERM), [{"from_kwh": 1489, "to_kwh": 1840}])

    def test_chosen_plan_worst_case_has_its_kwh(self):
        hou = sens.fine_usage_sweep("houston", min_term=sens.LOCKED_TERM, recs=self.recs["houston"])
        dal = sens.fine_usage_sweep("dallas", min_term=sens.LOCKED_TERM, recs=self.recs["dallas"])
        self.assertEqual(hou["chosen_at_1100_regret_max"], 9.72)
        self.assertEqual((dal["chosen_at_1100_regret_max"], dal["chosen_at_1100_regret_max_kwh"]), (187.09, 1174))


class Intervals(unittest.TestCase):
    def test_bootstrap_resamples_plans_by_hand(self):
        # Two plans, three points each. A draw of two plans is AA (1/4), AB (1/2) or BB (1/4), so the 2.5% and 97.5%
        # points are the AA and BB values: average error 0.02 to 0.06, share within 0.05 cents 0 to 1.
        b = baseline.bootstrap_by_plan({"A": [0.02, -0.02, 0.02], "B": [-0.06, 0.06, 0.06]}, draws=2000)
        self.assertEqual((b["plans"], b["points"]), (2, 6))
        for key, want in (("mae", 0.04), ("mae_low", 0.02), ("mae_high", 0.06),
                          ("share_within_half_step", 0.5), ("share_low", 0.0), ("share_high", 1.0)):
            self.assertAlmostEqual(b[key], want, places=12, msg=key)

    def test_bootstrap_weighs_points_not_plans(self):
        # Three points at 0.02 and one at 0.06: (0.06 + 0.06) / 4 = 0.03, and 3 of 4 points are within 0.05 cents.
        b = baseline.bootstrap_by_plan({"A": [0.02, 0.02, 0.02], "B": [0.06]}, draws=50)
        self.assertAlmostEqual(b["mae"], 0.03, places=12)
        self.assertAlmostEqual(b["share_within_half_step"], 0.75, places=12)

    def test_wilson_by_hand(self):
        # 8 of 10, z = 1.96: middle (0.8 + 0.19207) / 1.38415 = 0.71674, half-width 0.22659
        w = baseline.wilson(8, 10)
        self.assertAlmostEqual(w["low"], 0.4902, places=4)
        self.assertAlmostEqual(w["high"], 0.9433, places=4)
        # 10 of 10: the low end is 1 / (1 + z^2 / 10)
        self.assertAlmostEqual(baseline.wilson(10, 10)["low"], 0.7225, places=4)
        self.assertAlmostEqual(baseline.wilson(10, 10)["high"], 1.0, places=12)

    def test_percentile_between_neighbours(self):
        self.assertAlmostEqual(baseline.percentile([0.0, 10.0], 0.25), 2.5)

    def test_fast_first_plan_search_matches_reveal(self):
        import run
        recs, shape = sens.plan_set("dec22", "houston", sens.LOCKED_TERM), data.default_shape("houston")
        levels = range(1400, 1900, 7)
        slow = [k for k in levels if reveal(recs, seasonal_year(k, shape))["gap"] <= 0]
        self.assertTrue(slow)
        self.assertEqual(run.first_plan_levels(recs, shape, levels), slow)


class PlainAiBaseline(unittest.TestCase):
    def test_prompt_is_label_months_question(self):
        p = baseline.build_prompt("LABEL {months} TEXT", [779, 689, 738, 858, 1211, 1509, 1646, 1788, 1416, 1094, 755, 716])
        self.assertIn("<label>\nLABEL {months} TEXT\n</label>", p)
        self.assertIn("January: 779 kWh\nFebruary: 689 kWh\n", p)
        self.assertIn("December: 716 kWh\n", p)
        self.assertTrue(p.endswith("What would this home pay for the year? End with ANSWER: $<number>"))
        self.assertNotIn("credit", p.lower())

    def test_every_locked_plan_is_asked_once(self):
        q = baseline.questions()
        self.assertEqual([sum(x["area"] == a for x in q) for a in ("houston", "dallas")], [96, 94])
        self.assertEqual(len({(x["area"], x["plan_id"]) for x in q}), 190)

    def test_parse_answer(self):
        for text, want in (("so\nANSWER: $1,234.56", 1234.56), ("**ANSWER: $987**", 987.0), ("ANSWER: **$1,500.10**", 1500.10),
                           ("ANSWER: $100 no wait\nANSWER: $200", 200.0), ("answer: 1450.", 1450.0),
                           ("It costs $1,234.", None), ("ANSWER: cannot tell", None), ("ANSWER: $-5", None), ("ANSWER: $0", None),
                           ("", None)):
            self.assertEqual(baseline.parse_answer(text), want, msg=text)

    def test_accuracy_by_hand(self):
        # Model cost $1,000 each: $1,005 is within 1%, $1,040 within 5%, $900 is out, no answer is a miss in both.
        a = baseline.accuracy([(1005.0, 1000.0), (1040.0, 1000.0), (900.0, 1000.0), (None, 1000.0)])
        self.assertEqual((a["n"], a["no_usable_answer"], a["within_1pct"]["k"], a["within_5pct"]["k"]), (4, 1, 1, 2))
        self.assertEqual((a["median_abs_error_dollars"], a["largest_abs_error_dollars"], a["too_low"]), (40.0, 100.0, 1))

    def test_choice_by_hand(self):
        recs = [{"meta": {"id": i, "provider": p, "planName": i}} for i, p in (("1", "b"), ("2", "A"), ("3", "c"))]
        costs = {"1": 1000.0, "2": 1100.0, "3": 900.0}
        c = baseline.choice(recs, {"1": 950.0, "2": 950.0, "3": None}, costs)  # tie goes to provider A
        self.assertEqual((c["plan_id"], c["extra_cost_per_year"]), ("2", 200.0))
        self.assertEqual(baseline.choice(recs, {"1": None}, costs), {"plan_id": None})

    def test_steps(self):
        self.assertTrue(baseline.has_steps(toy_plan()))
        plain = toy_plan(credits=[], usageFees=[], energyTiers=[{"fromKwh": 0, "cents": 10.0}])
        self.assertFalse(baseline.has_steps(plain))
        plain["credits"] = [{"minKwh": 0, "maxKwh": None, "dollars": 5.0, "label": "autopay", "conditional": True}]
        self.assertFalse(baseline.has_steps(plain))

    def test_collect_with_a_mocked_reply(self):
        todo = [{"area": "toy", "plan_id": str(i), "prompt": f"made-up label {i}", "prompt_sha256": "x"} for i in range(5)]
        calls = []

        def ask(prompt):
            calls.append(prompt)
            if prompt.endswith("3") and len(calls) < 5:
                raise ConnectionError("line dropped")
            return {"text": "ANSWER: $1", "dollars": 0.25}

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "replies.jsonl"
            with self.assertRaises(ConnectionError):  # what was saved before the break stays saved
                baseline.collect(todo, ask, path, cap=2.0, worst_case=0.3, workers=1)
            got = {r["plan_id"] for r in baseline.read_replies(path)}
            self.assertTrue({"0", "1", "2"} <= got and "3" not in got)
            done = baseline.collect(todo, ask, path, cap=2.0, worst_case=0.3, workers=2)
            self.assertEqual((len(baseline.read_replies(path)), done["spent"], done["stopped_at_cap"]), (5, 1.25, False))
            before = len(calls)
            baseline.collect(todo, ask, path, cap=2.0, worst_case=0.3)  # nothing is asked twice
            self.assertEqual(len(calls), before)

    def test_collect_stops_before_the_cap(self):
        todo = [{"area": "toy", "plan_id": str(i), "prompt": "p", "prompt_sha256": "x"} for i in range(10)]
        with tempfile.TemporaryDirectory() as d:
            got = baseline.collect(todo, lambda p: {"text": "", "dollars": 0.5}, Path(d) / "r.jsonl", cap=2.0, worst_case=0.5)
        self.assertEqual((got["asked"], got["spent"], got["stopped_at_cap"]), (4, 2.0, True))

    def test_saved_replies_score_as_reported(self):
        # Recounts the paper's table from the raw reply text, without the scoring functions.
        replies = baseline.read_replies()
        block = baseline.plain_ai_block(replies)  # also checks that each saved prompt hash still matches
        near = 0
        for r in replies:
            rec = next(x for x in sens.plan_set("dec22", r["area"], 12) if x["meta"]["id"] == r["plan_id"])
            cost = annual_cost(rec["pricing"], sens.base_months(r["area"]))
            said = float(r["text"].rsplit("ANSWER:", 1)[1].strip(" $*\n").replace(",", ""))
            near += abs(said - cost) <= 0.01 * cost
        self.assertEqual((len(replies), near, block["pooled"]["plain_ai"]["within_1pct"]["k"]), (190, 163, 163))
        within = {k: (v["within_1pct"]["k"], v["n"]) for k, v in block["pooled"].items()}
        self.assertEqual((within["plain_ai_with_steps"], within["twelve_flat_months_with_steps"]), ((26, 31), (10, 31)))
        self.assertEqual((within["plain_ai_straight_line"], within["twelve_flat_months_straight_line"]), ((137, 159), (159, 159)))
        self.assertEqual(block["areas"]["houston"]["plain_ai"]["choice"]["extra_cost_per_year"], 24.65)
        self.assertEqual(block["areas"]["houston"]["lowest_advertised_price"]["choice"]["extra_cost_per_year"], 146.21)

    def test_delivery_split(self):
        split = baseline.after_the_fact(baseline.read_replies())
        printed, missing = split["label_prints_delivery"]["plain_ai"], split["label_leaves_it_out"]["plain_ai"]
        self.assertEqual((printed["n"], printed["within_1pct"]["k"]), (150, 145))
        self.assertEqual((missing["n"], missing["within_1pct"]["k"]), (40, 18))
        self.assertEqual((split["misses_beyond_1pct"], split["misses_too_low_by_exactly_the_delivery_charge"]), (27, 19))


if __name__ == "__main__":
    unittest.main()
