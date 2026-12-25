# The $146 Cliff: judge folder

Everything needed to rerun the model from scratch. No network, no API keys, no accounts.

**Earlier work and AI use.** The label data was read Dec 21, 2026 by my earlier app Wattch's AI label reader. The model,
notebook, spreadsheet, paper and video are new for this event (Dec 20-27, 2026), written with Claude Code (AI). The
paper's §8 and §9 say which part is which. An AI model (`claude-haiku-5-5`) is also the baseline the model is compared
with: it was asked once about each of 190 labels, and its raw replies are in `data/plain_ai/`. The model doesn't use them.

**Just want to look?** Open `the-146-cliff.html` in any browser (the notebook, already run, with every output and
chart). Or open `the-146-cliff-model.xlsx` in Excel, Numbers or Google Sheets: the "Bill model" sheet rebuilds the
$146.21 year with live formulas. (Use one of those apps: a file preview won't calculate the formulas.)

$146.21 is the mean of the 2023, 2024 and 2025 weather years. One year at a time it is $271.34 (2023), $146.27 (2024)
and $146.35 (2025); the notebook's Step 8 and the spreadsheet's "Weather years" sheet show all three.

## Run it (one command)

Python 3.9 or newer. From this folder:

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/jupyter nbconvert --to notebook --execute --inplace the-146-cliff.ipynb
```

That installs four packages into a local `.venv`, then runs the notebook top to bottom (about a minute) and saves the
outputs back into it. Every step ends with an `assert`, so if any number differs from the paper the run stops with
an error. (Windows: use `.venv\Scripts\pip` and `.venv\Scripts\jupyter`.)

Without Jupyter, the model alone: `python3 run.py` (needs only matplotlib), and the tests:
`python3 -m unittest discover -s tests` (46 tests).

## What is here

| File | What it is |
|---|---|
| `the-146-cliff.ipynb` | The notebook: runs the model, then rechecks each main number step by step |
| `the-146-cliff.html` | The same notebook as a web page, outputs saved |
| `the-146-cliff-model.xlsx` | The model as a spreadsheet (live bill formulas, the cliff rule, the κ test, all output tables) |
| `paper.md` | The paper |
| `run.py`, `model/` | The model (Python standard library + matplotlib) |
| `data/` | Frozen inputs: the Power to Choose plan list and label data read Dec 21, 2026 (Pacific), ERCOT load profiles, and the plain-AI prompt, rules and raw replies. sha256 list in `data/README.md` |
| `crosscheck/wattch_reference.csv` | Bills computed by my earlier app's code, used for check V0 |
| `outputs/`, `charts/` | Written by `run.py`: every number (`outputs/results.json`), the CSV tables, the six charts |
| `tests/` | 46 unit tests |
| `tools/ask_plain_ai.py` | The script that asked the AI model. It needs a key and a network; nothing else here does, and you don't need to run it |

## Sources

Each link was opened Dec 23, 2026.

- Plan list and labels: Power to Choose, https://www.powertochoose.org (plan data read Dec 21, 2026)
- How the site has been described as showing plans: Giberson, 2015, https://www.knowledgeproblem.com/p/gaming-the-rankings-on-the-texas-power-to-choose-website
- Label rule: 16 TAC 25.475(g)(2)(C), https://www.law.cornell.edu/regulations/texas/16-Tex-Admin-Code-SS-25-475
- Season shapes: ERCOT load profiles, https://www.ercot.com/mktinfo/loadprofile/alp
- Home mix (74% low-winter in Houston, 35% in Dallas): ERCOT "Profile Type Counts", https://www.ercot.com/files/docs/2021/10/21/Profile_Type_Counts.zip
- Texas average use: EIA-861M, https://www.eia.gov/electricity/data/eia861m/
- Earlier work: RateKit, https://github.com/jacobsaenger/ratekit

Source code: https://github.com/Vedu-2011/the-146-cliff · earlier app: https://github.com/Vedu-2011/wattch

## License

The code is under the MIT license (see `LICENSE`). That license does not cover the data. The label text belongs to the power
companies that wrote it, and the plan list, load profiles and usage numbers come from Power to Choose, ERCOT and EIA.
`data/README.md` says where each file came from, so check those sources before you reuse it.
