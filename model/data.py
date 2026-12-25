"""Loads the label data (copied read-only from the Wattch repo, see data/README.md) and applies Wattch's ranking rules."""
from __future__ import annotations

import csv
import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SNAPSHOTS = {"dec22": DATA / "dec22", "nov16": DATA / "nov16"}
PLAN_FILES = {"houston": "plans.json", "dallas": "plans-dallas.json"}
TEXT_DIRS = {"houston": "text", "dallas": "text-dallas"}
SEASON_FILES = {"houston": "seasons-houston.json", "dallas": "seasons-dallas.json"}
PROFILE_CSV = {"houston": "ercot-coast-residential-monthly.csv", "dallas": "ercot-ncent-residential-monthly.csv"}


@lru_cache(maxsize=None)
def load(snapshot: str = "dec22", area: str = "houston") -> dict:
    with open(SNAPSHOTS[snapshot] / PLAN_FILES[area], encoding="utf8") as f:
        return json.load(f)


@lru_cache(maxsize=None)
def delisted(snapshot: str = "dec22") -> frozenset:
    with open(SNAPSHOTS[snapshot] / "delisted.json", encoding="utf8") as f:
        d = json.load(f)
    return frozenset(d.get("houston", []) + d.get("dallas", []))


def plans(snapshot: str = "dec22", area: str = "houston") -> list[dict]:
    return load(snapshot, area)["plans"]


def rankable(snapshot: str = "dec22", area: str = "houston") -> list[dict]:
    """Plans that can honestly get a yearly price (Wattch's rule): label check verified, not prepaid, not variable-rate
    (a variable price can change monthly), and still listed on Power to Choose."""
    gone = delisted(snapshot)
    return [r for r in plans(snapshot, area)
            if r["check"]["status"] == "verified" and r["pricing"] and not r["meta"]["prepaid"]
            and r["meta"]["rateType"].lower() != "variable" and r["meta"]["id"] not in gone]


def ptc_top_pick(recs: list[dict]) -> dict | None:
    """The 'first plan': lowest printed average price at 1,000 kWh in the Power to Choose list (ties: 500 kWh price,
    then id). The live site's own order was not recorded; it has been described as lowest-1,000-kWh-price first."""
    if not recs:
        return None
    return sorted(recs, key=lambda r: (r["meta"]["ptc"]["k1000"], r["meta"]["ptc"]["k500"], r["meta"]["id"]))[0]


@lru_cache(maxsize=None)
def _seasons(name: str) -> dict:
    with open(SNAPSHOTS["dec22"] / name, encoding="utf8") as f:
        return json.load(f)


def shapes() -> dict[str, list[float]]:
    """Every 12-month usage shape the model is tested with (each sums to ~12, mean 1)."""
    h, d, tx = _seasons("seasons-houston.json"), _seasons("seasons-dallas.json"), _seasons("seasons.json")
    return {
        "houston_ercot_mix": h["shape"],          # Wattch default: ERCOT COAST residential profiles, mixed by home counts
        "houston_low_winter": h["compare"]["RESLOWR_COAST"],   # ERCOT class: winter use low compared with spring and fall
        "houston_high_winter": h["compare"]["RESHIWR_COAST"],  # ERCOT class: winter use high (as with electric heat; ERCOT's
                                                               # usage class, not a measured heating type)
        "dallas_ercot_mix": d["shape"],
        "texas_eia861m": tx["shape"],             # statewide metered sales per customer (EIA-861M)
        "flat": [1.0] * 12,
    }


def mix_weights(area: str) -> dict[str, int]:
    """ERCOT's count of homes on each residential profile (low-winter, high-winter) that weights the area's shape."""
    w = _seasons(SEASON_FILES[area])["weights"]
    return {k: v for k, v in w.items() if k.startswith("RES")}


def ercot_average_kwh(area: str) -> float:
    """Monthly average use of a home on ERCOT's own mix for the area (mean of the profile's 12 monthly kWh)."""
    k = _seasons(SEASON_FILES[area])["kwhPerHome"]
    return sum(k) / len(k)


@lru_cache(maxsize=None)
def _profile_rows(area: str) -> tuple:
    """ERCOT's raw monthly kWh per home for each residential profile and year (data/dec22/sources/)."""
    with open(SNAPSHOTS["dec22"] / "sources" / PROFILE_CSV[area], encoding="utf8") as f:
        return tuple((r["profile"], int(r["year"]), int(r["month"]), float(r["kwh"])) for r in csv.DictReader(f))


def weather_years(area: str) -> list[int]:
    """The years averaged into the area's stored season shape (2023, 2024, 2025)."""
    return list(_seasons(SEASON_FILES[area])["years"])


def mix_kwh(area: str, years: tuple[int, ...]) -> list[float]:
    """Monthly kWh of the area's home mix (each profile weighted by ERCOT's home count), averaged over the given years."""
    w = mix_weights(area)
    total = sum(w.values())
    kwh = {(p, y, m): k for p, y, m, k in _profile_rows(area)}
    return [sum(w[p] * sum(kwh[(p, y, m)] for y in years) / len(years) for p in w) / total for m in range(1, 13)]


def profile_kwh(area: str, profile: str, years: tuple[int, ...]) -> list[float]:
    kwh = {(p, y, m): k for p, y, m, k in _profile_rows(area)}
    return [sum(kwh[(profile, y, m)] for y in years) / len(years) for m in range(1, 13)]


def year_shape(area: str, year: int) -> list[float]:
    """One weather year's season shape: the home mix in that year, divided by its own monthly mean (mean 1). The stored
    shape is the mean of these three yearly shapes (rounded to 4 decimals)."""
    k = mix_kwh(area, (year,))
    mean = sum(k) / 12
    return [x / mean for x in k]


def profile_shape(area: str, profile: str) -> list[float]:
    """The stored season shape of one ERCOT residential profile (mean of 2023-25, as in the seasons file)."""
    return _seasons(SEASON_FILES[area])["compare"][profile]


def profile_level(area: str, profile: str) -> float:
    """How much a profile's home uses compared with the area's mixed home (mean monthly kWh, all years): about 0.954
    for Houston's high-winter profile, 1.016 for low-winter."""
    years = tuple(weather_years(area))
    return (sum(profile_kwh(area, profile, years)) / 12) / (sum(mix_kwh(area, years)) / 12)


def default_shape(area: str) -> list[float]:
    s = shapes()
    return s["dallas_ercot_mix"] if area == "dallas" else s["houston_ercot_mix"]


def label_text(area: str, plan_id: str, snapshot: str = "dec22") -> str | None:
    p = SNAPSHOTS[snapshot] / TEXT_DIRS[area] / f"{plan_id}.txt"
    return p.read_text(encoding="utf8") if p.exists() else None
