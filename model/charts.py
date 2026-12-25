"""Static PNG charts for paper.md and devpost.md. Light mode only (static images); palette slots 1-3 of the
dataviz reference palette (validated: blue, orange, aqua), text in neutral inks, never in series colors."""
from __future__ import annotations

import csv
import textwrap
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
DPI = 200

plt.rcParams.update({
    "font.family": ["Avenir Next", "Helvetica", "DejaVu Sans"],
    "font.size": 11, "text.color": INK, "axes.labelcolor": INK2, "axes.edgecolor": GRID,
    "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.spines.left": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "ytick.major.size": 0, "xtick.major.size": 0, "axes.axisbelow": True, "text.parse_math": False, "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
})


def _title(fig, title: str, sub: str) -> None:
    fig.text(0.04, 0.95, title, fontsize=15, fontweight="bold", color=INK, va="top")
    fig.text(0.04, 0.885, sub, fontsize=10.5, color=INK2, va="top")


def _note(fig, text: str) -> None:
    fig.text(0.04, 0.025, text, fontsize=8.5, color=INK2, va="bottom")


def decision_chart(res: dict, path: Path) -> Path:
    """Extra yearly cost of the first plan (lowest 1,000 kWh price) vs. the cheapest 12-month plan, by months at or under its 999 kWh
    credit line (closed form bars, full-model dots on top)."""
    b = res["model"]["houston"]["locked_12"]
    cfb = b["closed_form"]
    th = int(b["pick"]["credit_threshold_kwh"])
    ns = [g["N"] for g in cfb["gap_by_months_under"]]
    ys = [g["extra_cost"] for g in cfb["gap_by_months_under"]]
    fig, ax = plt.subplots(figsize=(10, 6))
    fig.subplots_adjust(top=0.78, bottom=0.16, left=0.09, right=0.97)
    colors = [BLUE if y <= 0 else ORANGE for y in ys]
    ax.bar(ns, ys, width=0.72, color=colors, edgecolor=SURFACE, linewidth=2, zorder=2)
    dots = {}
    for r in cfb["check_vs_full_model"]["rows"]:
        dots.setdefault(r["N"], r["full_model"])
    ax.scatter(list(dots), list(dots.values()), s=46, color=INK, zorder=3, edgecolor=SURFACE, linewidth=2,
               label="full model (31 season swings)")
    ax.axhline(0, color=INK2, linewidth=1)
    n_now = cfb["months_under_threshold"]
    ax.annotate(f"Houston home averaging 1,100 kWh a month:\n{n_now} months at {th:,} kWh or less → +${b['gap_model']:,.2f}/yr",
                xy=(n_now, ys[n_now]), xytext=(1.2, max(ys) * 0.62), fontsize=10.5, color=INK, fontweight="bold",
                arrowprops={"arrowstyle": "-", "color": INK2, "lw": 1})
    k = cfb["first_plan_wins_if_N_at_most"]
    ax.text(8.5, min(ys) * 0.5, f"Below zero: the first plan is cheaper.\nThat needs {k} or fewer months at {th:,} kWh or less.",
            ha="center", fontsize=10, color=INK)
    ax.set_xticks(ns)
    ax.set_xlabel(f"Months in the year at {th:,} kWh or less (same yearly use, {b['annual_kwh']:,.0f} kWh)")
    ax.set_ylabel("Extra cost per year ($)")
    ax.legend(loc="upper left", frameon=False, fontsize=9.5)
    _title(fig, "One count decides it: months under the credit line",
           f"{b['pick']['name']} (lowest 1,000 kWh price, the first plan) vs. {b['best']['name']} (cheapest 12-month price)")
    _note(fig, "Bars: closed form C = 12α + βU − credit×(12 − N). Dots: full bill model on real label data. "
               "Houston plans as read on Dec 21, 2026 (Pacific).")
    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return path


def tornado_chart(res: dict, path: Path, area: str = "houston", set_name: str = "locked_12") -> Path:
    t = res["model"][area][set_name]["sensitivity"]["tornado"]
    base = t["base_gap"]
    rows = [r for r in t["rows"] if r["swing"] >= 1.0][::-1]
    fig, ax = plt.subplots(figsize=(10, 6))
    fig.subplots_adjust(top=0.78, bottom=0.2, left=0.36, right=0.95)
    for i, r in enumerate(rows):
        pair = sorted(((r["low"], BLUE), (r["high"], ORANGE)), key=lambda vc: -abs(vc[0] - base))  # far bar first
        for val, color in pair:
            ax.barh(i, val - base, left=base, height=0.56 if color == BLUE else 0.4, color=color, edgecolor=SURFACE, linewidth=2, zorder=2)
            ax.text(val + (6 if val >= base else -6), i, f"${val:,.0f}", va="center",
                    ha="left" if val >= base else "right", fontsize=9.5, color=INK)
    ax.axvline(base, color=INK, linewidth=1.2, zorder=3)
    ax.set_ylim(-1.1, len(rows) - 0.5)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r["input"] for r in rows], fontsize=10, color=INK)
    ax.grid(axis="y", visible=False)
    lo, hi = min(min(r["low"], r["high"]) for r in rows), max(max(r["low"], r["high"]) for r in rows)
    ax.set_xlim(lo - 45, hi + 45)
    ax.set_xlabel("Extra yearly cost of the first plan ($)")
    ax.text(base, -0.75, f"base ${base:,.2f}", ha="center", va="center", fontsize=9.5, color=INK, fontweight="bold")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=BLUE, label="first setting"), Patch(color=ORANGE, label="second setting")],
              loc="lower left", bbox_to_anchor=(0.0, 1.02), ncol=2, frameon=False, fontsize=9.5)
    _title(fig, "What moves the answer, one input at a time",
           f"{area.title()}, {'all ranked plans, including 3-month prices' if set_name == 'all_plans' else 'plans with a 12-month price lock'}. "
           "Settings are listed as first / second.")
    _note(fig, textwrap.fill("No visible effect (under $1): " + "; ".join(r["input"] for r in t["rows"] if r["swing"] < 1.0)
                             + ".", 150))
    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return path


def regret_chart(res: dict, path: Path, area: str = "houston", set_name: str = "locked_12") -> Path:
    rows = res["model"][area][set_name]["sensitivity"]["regret"]["rows"]
    x = [100 * r["usage_change"] for r in rows]
    series = [("regret_first_plan", "Lowest 1,000 kWh price (first plan)", ORANGE),
              ("regret_median_plan", "A typical (median) plan", AQUA),
              ("regret_chosen_at_1100", "Plan this model picks at 1,100 kWh", BLUE)]
    fig, ax = plt.subplots(figsize=(10, 6))
    fig.subplots_adjust(top=0.78, bottom=0.16, left=0.09, right=0.72)
    for key, label, color in series:
        y = [r[key] for r in rows]
        ax.plot(x, y, color=color, linewidth=2, zorder=2)
        ax.scatter(x, y, s=40, color=color, edgecolor=SURFACE, linewidth=2, zorder=3)
        ax.text(x[-1] + 8, y[-1] + 8, f"{label}\nworst ${max(y):,.0f}", va="center", fontsize=9.5, color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{v:+.0f}%" if v else "0" for v in x])
    ax.set_xlabel("True average use vs. the 1,100 kWh guess")
    ax.set_ylabel("Money lost vs. the best plan in hindsight ($/yr)")
    ax.set_ylim(bottom=0)
    _title(fig, "If you guess your usage wrong, how much do you lose?",
           f"{area.title()}, plans with a 12-month price lock, real seasonal shape scaled to each usage level")
    _note(fig, "Regret = yearly cost of the plan you chose minus the cheapest plan at your true usage.")
    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return path


def validation_chart(out_dir: Path, res: dict, path: Path) -> Path:
    with open(out_dir / "validation_rows.csv", encoding="utf8") as f:
        rows = [r for r in csv.DictReader(f) if r["status"] == "verified"]
    errs = [float(r["model_unrounded"]) - float(r["printed_ai"]) for r in rows]
    v = res["validation"]["pooled_verified_V1"]
    fig, ax = plt.subplots(figsize=(10, 6))
    fig.subplots_adjust(top=0.78, bottom=0.16, left=0.09, right=0.97)
    ax.axvspan(-0.05, 0.05, color="#eef4fc", zorder=0)
    bins = [e + (1e-9 if e > 0 else -1e-9 if e < 0 else 0) for e in (round(i / 100 - 0.10, 2) for i in range(21))]  # exact ±0.05 counts inside
    ax.hist(errs, bins=bins, color=BLUE, edgecolor=SURFACE, linewidth=2, zorder=2)
    ax.text(0.055, ax.get_ylim()[1] * 0.97, "Shaded: ±0.05¢. The label rounds\nto 0.1¢, so anything inside\nthe band is a perfect match.", ha="left", va="top",
            fontsize=9.5, color=INK)
    ax.set_xlabel("Model average price minus the label's printed average (¢ per kWh)")
    ax.set_ylabel("Label prices (plan × usage level)")
    _title(fig, f"{v['n']} printed prices, reproduced from the label's own terms",
           f"Average miss {v['mae']:.3f}¢, worst {v['max_abs']:.3f}¢; {100 * v['share_within_half_step']:.1f}% inside "
           f"the rounding band. Houston + Dallas, 500/1,000/2,000 kWh.")
    plans = {r["area"] + r["plan_id"] for r in rows}
    with_regex = {r["area"] + r["plan_id"] for r in rows if r["printed_regex"]}
    disagree = {r["area"] + r["plan_id"] for r in rows if r["printed_regex"]
                and abs(float(r["printed_regex"]) - float(r["printed_ai"])) > 0.001}
    _note(fig, f"Verified plans only ({len(plans)} labels). A separate regex reader (no AI) agrees with the label reader on "
               f"{len(with_regex) - len(disagree)} of the {len(with_regex)} labels it can read.")
    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return path


def sweep_chart(out_dir: Path, res: dict, path: Path, area: str = "houston", set_name: str = "locked_12") -> Path:
    """Regret at every whole kWh within ±25% of 1,100 kWh: the first plan jumps; the plan chosen at 1,100 stays low."""
    with open(out_dir / f"usage_sweep_1kwh_{area}_{set_name}.csv", encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    x = [int(r["avg_kwh"]) for r in rows]
    first = [float(r["first_plan_regret"]) for r in rows]
    chosen = [float(r["chosen_at_1100_regret"]) for r in rows]
    fine = res["model"][area][set_name]["sensitivity"]["regret_every_kwh_within_25pct"]
    lo, hi = fine["first_plan_regret_min"], fine["first_plan_regret_max"]
    fig, ax = plt.subplots(figsize=(10, 6))
    fig.subplots_adjust(top=0.78, bottom=0.16, left=0.09, right=0.97)
    ax.plot(x, first, color=ORANGE, linewidth=1.6, zorder=2)
    ax.plot(x, chosen, color=BLUE, linewidth=2, zorder=2)
    ax.text(x[0], max(first[:90]) + 18, "Lowest 1,000 kWh price (first plan)", ha="left", fontsize=10, color=INK)
    ax.text(x[-1], max(chosen) + 14, f"Plan this model picks at 1,100 kWh (never more than ${fine['chosen_at_1100_regret_max']:,.2f})",
            ha="right", fontsize=10, color=INK)
    for pt, dy in ((lo, -38), (hi, 22)):
        ax.scatter([pt["avg_kwh"]], [pt["dollars"]], s=40, color=INK, zorder=3, edgecolor=SURFACE, linewidth=2)
        ax.text(pt["avg_kwh"], pt["dollars"] + dy, f"${pt['dollars']:,.2f} at {pt['avg_kwh']:,} kWh", ha="center", fontsize=10,
                color=INK, fontweight="bold")
    ax.axvline(1100, color=INK2, linewidth=1, linestyle=(0, (3, 3)))
    ax.text(1104, 8, "1,100 kWh", fontsize=9.5, color=INK2)
    ax.set_ylim(bottom=0, top=max(first) * 1.2)
    ax.set_xlabel("Average monthly use (kWh), every whole number from 825 to 1,375")
    ax.set_ylabel("Money lost vs. the cheapest plan ($/yr)")
    _title(fig, f"The first plan swings from ${lo['dollars']:,.0f} to ${hi['dollars']:,.0f} a year",
           f"{area.title()}, plans with a 12-month price lock, real seasons. Each small change in use moves months across 999 kWh.")
    _note(fig, f"{fine['levels']} usage levels, each a full 12-month bill for every plan. Regret = cost of the plan minus the cheapest plan at that use.")
    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return path


def make_all(res: dict, out_dir: Path, chart_dir: Path) -> list[Path]:
    chart_dir.mkdir(exist_ok=True)
    return [
        decision_chart(res, chart_dir / "1-decision-months-under-credit.png"),
        tornado_chart(res, chart_dir / "2-tornado-houston-locked12.png"),
        regret_chart(res, chart_dir / "3-regret-usage-error.png"),
        validation_chart(out_dir, res, chart_dir / "4-validation-residuals.png"),
        tornado_chart(res, chart_dir / "5-tornado-houston-all-plans.png", "houston", "all_plans"),
        sweep_chart(out_dir, res, chart_dir / "6-usage-sweep-every-kwh.png"),
    ]


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    with open(root / "outputs" / "results.json", encoding="utf8") as f:
        make_all(json.load(f), root / "outputs", root / "charts")
