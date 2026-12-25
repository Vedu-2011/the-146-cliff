# Data: where every file came from

Nothing here was invented. Every file in `dec22/` and `nov16/` is a byte-for-byte copy of a file in the Wattch repo
(my earlier app, https://github.com/Vedu-2011/wattch), read with `git show` and never edited. `plain_ai/` is new for this event.

| Folder | Copied from Wattch commit | What it is |
|---|---|---|
| `dec22/` | `5c88145` (Dec 22 2026); the data itself landed in `ecddd3a` (Dec 21 2026, 22:10 PT) | The newest read of every Houston and Dallas electricity facts label |
| `nov16/` | `eb0b642` (Nov 20 2026, branch `overnight`) | The first read, Nov 16 2026. Used only for the "do prices drift?" test |
| `plain_ai/` | not from Wattch; made Dec 25 2026 | The plain-AI baseline (below) |

"dec22" is the UTC date in `builtAt` (`2026-12-22T06:01:30Z` = Dec 21, 10:01 PM Pacific).

## Plan files (`plans.json` = Houston / CenterPoint, `plans-dallas.json` = Dallas / Oncor)

- **Source list:** Power to Choose CSV export, `https://www.powertochoose.org/en-us/Plan/ExportToCsv` (the Texas
  state shopping site). That gives each plan's id, provider, name, term, and the three printed average prices
  (`meta.ptc.k500/k1000/k2000`).
- **Pricing:** each plan's Electricity Facts Label (EFL, the PDF the law requires) was downloaded and read by an AI
  model (`claude-haiku-5-5`, named in the file's `model` field) into the `pricing` fields: base charge, energy
  tiers, delivery (TDU) charges, bill credits, usage fees, amortized fees, time-of-use periods, term, and the label's
  own printed averages (`pricing.labelAvg`).
- **Check:** Wattch then recomputed the label's three averages from the extracted pricing. `check.status` is
  `verified` (all three within 0.11¢), `mismatch`, or `unread`. The raw label text is kept in `text/` and
  `text-dallas/` so the printed averages can be re-read without AI (my regex reader in `model/validate.py`).
- **Manual:** `manual/*.json` are six Houston labels that were hand-read (by Claude Code, Nov 15 2026, during the
  earlier Wattch build) because the AI reader missed a part of the label (e.g. a day-hours credit). Each file says
  why and stores the sha256 of the label text it was read from. Wattch's ingest uses them in place of the AI read.

| File | builtAt (UTC) | verified / mismatch / unread |
|---|---|---|
| dec22/plans.json | 2026-12-22T06:01:30Z | 157 / 2 / 13 |
| dec22/plans-dallas.json | 2026-12-22T06:08:44Z | 152 / 5 / 13 |
| nov16/plans.json | 2026-11-16T07:03:52Z | 171 / 1 / 0 |
| nov16/plans-dallas.json | 2026-11-16T08:32:43Z | 154 / 2 / 16 |

`delisted.json` lists plans the state site had removed at read time; they are never ranked.

## Plain-AI baseline (`plain_ai/`)

| File | What it is |
|---|---|
| `PLAN.md` | The rules: which plans, which AI model, how an answer is read and scored. Saved before the first label was sent and not changed since |
| `prompt.txt` | The one prompt. `{label}` becomes the full saved label text and `{months}` the 12 monthly kWh |
| `replies.jsonl` | One line per plan (96 Houston, 94 Dallas): the raw reply of `claude-haiku-5-5`, when it was asked, tokens, cost and the sha256 of the prompt sent |

Asked once by `tools/ask_plain_ai.py` through the paid API ($0.14). `run.py` only reads the file. These answers are a
comparison; nothing in the model uses them.

## Season shapes (how usage moves across the year)

| File | Source | Years |
|---|---|---|
| `seasons-houston.json` | ERCOT Backcasted (Actual) Load Profiles, `RESLOWR_COAST` and `RESHIWR_COAST`, mixed by ERCOT's count of CenterPoint homes on each profile (1,868,817 and 650,559; counts dated 2026-11-02). https://www.ercot.com/mktinfo/loadprofile/alp | 2023–2025 |
| `seasons-dallas.json` | Same, `RESLOWR_NCENT` / `RESHIWR_NCENT`, Oncor counts (947,346 and 1,745,928) | 2023–2025 |
| `seasons.json` | EIA Form EIA-861M, Texas residential sales and customers (statewide). https://www.eia.gov/electricity/data/eia861m/ | 2023–2025 |
| `sources/*.csv` | The raw monthly numbers and profile counts behind the three files above | |

The home counts come from ERCOT's "Profile Type Counts" (file "Profile Type Counts 20261102.xlsx" in https://www.ercot.com/files/docs/2021/10/21/Profile_Type_Counts.zip, linked from https://www.ercot.com/mktinfo/loadprofile); local copies: `sources/ercot-profile-counts-centerpoint-20261102.csv` and `sources/ercot-profile-counts-oncor-ncent-20261102.csv`. Houston (CenterPoint): 1,868,817 of 2,519,376 homes = 74.18% low-winter. Dallas (Oncor): 947,346 of 2,693,274 = 35.17% low-winter. "Low-winter" / "high-winter" are ERCOT's usage classes, not a measured heating type.

The stored shape is the mean of the three weather years' shapes (each year's mix divided by its own mean), to 4 decimals. `run.py` also runs each year on its own (`outputs/weather_years_*.csv`), straight from the raw `sources/*.csv`.

A load profile is ERCOT's modeled use pattern for homes in that class. It is not a meter reading of any one home.

## sha256 (to prove nothing changed)

```
7ad91b15f8cc169bd31964409f48cba313daf98e4af42157dafd147282089a9a  dec22/delisted.json
32712106d2b32639fece02ae1b0f2e3799125df97081a18e8b6c0560515c7931  dec22/plans-dallas.json
dc0204e317d22d13d0f179a7615da4fba450132d366763a354cc4cc5d382794f  dec22/plans.json
0f0d027814ef21964ef8b25634a61ba5140de892dc9e917be501fb6e9485ca54  dec22/seasons-dallas.json
f6b6ad443259b0e9bf53be8efa1d3d1023087b7ade9da3fc88302194933fca0d  dec22/seasons-houston.json
10ef26cb83f93e72b39ed3c8d077268c373580023c095a1929c40534b4789d45  dec22/seasons.json
80dc74c77e7dd04f25bdfeb31f78f92e9460b7d69e95df8fd22e51d5e5af9525  nov16/delisted.json
17b778b89cf8c650ed2cb3f4ee06686733926d0f90dc2fb1035ab8d54b55225d  nov16/plans-dallas.json
09c94796a1da2bd1835fd67a1954b1b86661c688588376f47c3a2e28f21ac021  nov16/plans.json
a59cc499ce3772d2b34b58605286dba95df9312c791679d58e64c45b0b5108cc  plain_ai/PLAN.md
61e536c01b58a22dcbbfd355cd052d137c0a93b8a279e49b7dcf85d98e8a0253  plain_ai/prompt.txt
572fa9f5082b80e4fec682299ea2b2475713c99dced3f259c19075784bc27ccb  plain_ai/replies.jsonl
```

Check with `cd data && shasum -a 256 dec22/*.json nov16/*.json plain_ai/*`.
