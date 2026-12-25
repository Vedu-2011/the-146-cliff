"""Ranking and the 'reveal' (first plan, lowest printed 1,000 kWh price, vs. the cheapest plan for your year), as in Wattch."""
from __future__ import annotations

from typing import Sequence

from .bill import annual_cost, seasonal_year, flat_year, to_cents
from .data import ptc_top_pick


def rank(recs: list[dict], months: Sequence[float], **kw) -> list[tuple[dict, float]]:
    """All plans sorted by C_p(Q) (ties: provider, then id, as Wattch does)."""
    scored = [(r, annual_cost(r["pricing"], months, **kw)) for r in recs]
    scored.sort(key=lambda x: (x[1], x[0]["meta"]["provider"].lower(), x[0]["meta"]["id"]))
    return scored


def year(kwh: float, shape: Sequence[float] | None) -> list[float]:
    return flat_year(kwh) if shape is None else seasonal_year(kwh, shape)


def reveal(recs: list[dict], months: Sequence[float], **kw) -> dict:
    """gap = C_{ptc pick}(Q) - min_p C_p(Q): what choosing the first plan costs over this year."""
    ranked = rank(recs, months, **kw)
    best_rec, best_cost = ranked[0]
    pick = ptc_top_pick(recs)
    pick_cost = next(c for r, c in ranked if r is pick)
    pick_rank = next(i for i, (r, _) in enumerate(ranked) if r is pick) + 1
    costs = sorted(c for _, c in ranked)
    median = costs[len(costs) // 2] if len(costs) % 2 else (costs[len(costs) // 2 - 1] + costs[len(costs) // 2]) / 2
    return {"best": best_rec, "best_cost": best_cost, "pick": pick, "pick_cost": pick_cost, "pick_rank": pick_rank,
            "n": len(ranked), "gap": to_cents(pick_cost - best_cost), "median_cost": median, "ranked": ranked}
