# The 1,000 kWh price hides a $146 cliff: a checked model of what a Texas power plan costs in a year

*The cliff is a $125 monthly credit lost in any month at 999 kWh or less; $146 is the yearly cost at the base case.*

GIL Math Modeling, Dec 2026. Everything below is reproduced by `python3 run.py` (README.md) and by the notebook
(`the-146-cliff.ipynb`); the numbers are in `outputs/results.json` and the CSV files next to it. Data: Power to Choose plan list and 172 Houston + 170 Dallas Electricity Facts Labels, read
Dec 21 2026 by my earlier app Wattch's AI label reader (earlier work, §8; AI use, §9; `data/README.md`).

## 1. Problem

Homes in Houston and Dallas choose their own electricity plan. The state's shopping site, Power to Choose, has been described as showing the
lowest price at 1,000 kWh first [Giberson 2015, https://www.knowledgeproblem.com/p/gaming-the-rankings-on-the-texas-power-to-choose-website]. That average price is printed on each plan's Electricity Facts Label (EFL). The label also prints averages at
500 and 2,000 kWh. A real home does not use 1,000 kWh every month: ERCOT's load profiles for Houston homes, mixed by how many homes are on each, come to 837 kWh
in February and 2,170 kWh in August for a home on that mix (1,334.9 kWh a month). My base case scales the same shape to
1,100 kWh a month: 689 and 1,788.

Some plans are built around the 1,000 kWh point. The plan with the lowest 1,000 kWh price on Power to Choose's Houston list on Dec 21 (Budget
Power Prime 12) prints **6.1¢** at 1,000 kWh but 19.1¢ at 500 and 12.1¢ at 2,000, because it pays a $125 credit in any
month its use "exceeds 999 kWh". **Question:** Among plans locked for 12 months, how much more does a Houston home averaging 1,100 kWh pay by picking
the plan with the lowest 1,000 kWh price, and when does that choice still win? (I also check when switching away does
*not* pay.)

**Earlier work by others.** The 1,000 kWh credit trick is known. Giberson (2015) showed that the top plans on Power to
Choose add a bill credit near 1,000 kWh that "creates a low-price sweet spot at 1000 kWh" [Knowledge Problem, "Gaming
the Rankings on the Texas Power to Choose Website", https://www.knowledgeproblem.com/p/gaming-the-rankings-on-the-texas-power-to-choose-website].
RateKit, the open-source engine of the Your Real Rate app, reads labels, keeps a plan only if it reproduces the three
printed prices within 0.1¢, and ranks plans by a home's own 12 months (https://github.com/jacobsaenger/ratekit). This
paper does not claim the cliff as a discovery. It adds validation against the printed EFL points with error sizes
(§4), sensitivity of the answer (§5), and closed-form breakeven and switching rules, each tested against the full
model (§3).

## 2. Model

**Monthly bill.** For plan *p* and monthly use *q* kWh, every term comes from a field on the label:

$$B_p(q)=E_p(q)+F_p+\frac{t_p\,q}{100}+T_p+\sum_i f_i\,[q<b_i]+\sum_j \frac{A_j}{n_j}-\sum_k c_k\,[\ell_k\le q\le h_k]$$

| Term | Meaning | Label field (`pricing.*`) |
|---|---|---|
| $E_p(q)=\sum_i r_i\,\max(0,\min(q,u_{i+1})-u_i)/100$ | energy charge, tiered blocks ($r_i$ ¢/kWh from $u_i$ kWh) | `energyTiers[].cents`, `.fromKwh` |
| $E_p(q)=q\sum_k s_k r_k/100$ | energy charge, time-of-use, at the label's shares $s_k$ | `touPeriods[].cents`, `.share` |
| $F_p$ | base charge, $/month | `baseChargeDollars` |
| $t_p$, $T_p$ | delivery (TDU) charge, ¢/kWh and $/month | `tduCentsPerKwh`, `tduMonthlyDollars` |
| $f_i$, $b_i$ | usage fee if use is below $b_i$ | `usageFees[].dollars`, `.belowKwh` |
| $A_j$, $n_j$ | fee spread over $n_j$ months | `amortizedFees[].dollars`, `.months` |
| $c_k$, $\ell_k$, $h_k$ | bill credit for use in $[\ell_k,h_k]$ | `credits[].dollars`, `.minKwh`, `.maxKwh` |
| $a_p(q)=100\,B_p(q)/q$ | the label's "average price" | `labelAvg.k500/k1000/k2000` (printed) |

Label averages are rounded to 0.1¢, as the label rule says; bills are rounded half-up to cents each month, as the
earlier Wattch app does.

**Yearly cost.** A home with average use $\bar q$ and season shape $s_1..s_{12}$ (mean 1) uses $q_m=\mathrm{round}(\bar q\,s_m)$
in month $m$, and pays $C_p=\sum_{m=1}^{12}B_p(q_m)$. Base case: $\bar q=1{,}100$ kWh (the earlier app's level; the
Texas average is 1,117 kWh in EIA-861M, 2023–25) with the Houston shape from ERCOT's residential load profiles for the
Coast zone, averaged over the 2023, 2024 and 2025 weather years and mixed by how many CenterPoint homes are on each profile: 779, 689, 738, 858, 1,211, 1,509, 1,646, 1,788,
1,416, 1,094, 755, 716 kWh (Jan–Dec; 13,199 kWh a year). A home on ERCOT's own Houston mix uses more (1,334.9 kWh a
month, 16,019 a year), so I report it too. The mix leans one way: 74% of those Houston homes (1,868,817 of 2,519,376, ERCOT's profile counts) are on
the low-winter profile (in Dallas it is 35%), and §5 shows the answer for the other 26%. "Low-winter" and "high-winter"
are ERCOT's usage classes (winter use low or high compared with spring and fall), not a measured heating type.

**Decision.** The gap is $G=C_{\text{first}}-\min_p C_p$, where "first" is the plan with the lowest printed 1,000 kWh price on Power to Choose's list. Plans ranked: label read and checked, fixed price, not prepaid, still listed.

**Assumptions.** (A1) The label's terms hold at every usage level (the first plan's label says its price is "based on the following components"; some other labels say "calculated using"). (A2) Prices stay as printed for the comparison year. That is only true for plans locked
for at least 12 months, so my **primary set is `locked_12`** (96 Houston plans). The earlier app ranked all 142
plans, including 3-month plans whose price may change after month 3; I report that set too. (A3) Billing months =
calendar months. (A4) Taxes and city fees are left out (not on labels). A percentage tax multiplies every bill by
$1+r$, so it keeps the order and scales the gap by $1+r$. (A5) Time-of-use plans use the label's assumed shares.
(A6) A credit applies when $q\ge\ell_k$, as the AI reader stored it; §4 checks the wording without AI. (A7) The season
shape is the mean of three weather years; §5 runs each year on its own.

## 3. Closed forms (worked out this week)

These turn the simulation into rules a person can check by hand. Each is checked against the full model (a
consistency check of the algebra and the code, not independent validation).

**3.1 Simple plans are straight lines.** If a plan has no tier, fee or credit threshold between 200 and 4,000 kWh
(82 of 96 locked Houston plans), then $C_p=12\alpha_p+\beta_p U$ with $U=\sum q_m$: the season shape drops out. The
cheapest simple plan is the lower envelope of these lines, with exact crossovers: Energy Texas No Bull 12 up to
11,811 kWh/yr, then TRUE POWER True Value 12 (fixed $58.80/yr, 11.3511¢/kWh) to 23,573.5 kWh/yr, then Chariot Bright
Nights 12. True Value 12 is the cheapest plan of all at the base case: $1,557.03.

**3.2 The cliff rule.** For a plan with one credit $c$ at threshold $\theta$, compared with a simple plan:

$$C_{\text{cliff}}-C_{\text{simple}} = 12\Delta\alpha+\Delta\beta\,U - c\,(12-N_\theta),\qquad N_\theta=\#\{m: q_m<\theta\}.$$

For Houston's first plan ($\theta=999$) $N$ is the number of months at 999 kWh or less, in the label's words; the model
gives the credit from 999 itself (A6), and no base-case month is exactly 999.

For Houston's first plan vs. True Value 12, both have the same base and delivery charges and energy prices of 11.58
and 4.79¢, so $\Delta\alpha=0$, $\Delta\beta=0.0679$ \$/kWh and

$$D(U,N)=0.0679\,U-125\,(12-N).\qquad\textbf{The first plan costs no more iff } N\le\frac{1500-0.0679\,U}{125}.$$

$D$ is the signed difference (it is −603.79 at $N=0$); $D=G$ here whenever $D>0$, since True Value 12 is then the
cheapest plan. At the base case ($U=13{,}199$, $N=6$: Nov–Apr) $D=125N-603.79=\$146.21=G$, and the cutoff is $N\le4$. The cutoff moves
with $U$: $N\le7$ at 8,000 kWh a year, $N\le2$ at 17,400. A home on ERCOT's own Houston mix ($U=16{,}019$, $N=5$) pays
$212.67 more. Against the full model the formula is within $0.03 at 31 season strengths (cent rounding). In Dallas
($U=13{,}202$, $N=7$) the gap is $253.85; for a home on ERCOT's own Dallas mix ($U=16{,}276$, $N=3$) it is **$0**: there
the first plan is the cheapest.

![Figure 1](charts/1-decision-months-under-credit.png)
*Figure 1. Extra cost of the first plan by months at 999 kWh or less. Bars: the closed form $125N-603.79$. Dots: the full bill model at 31 season strengths (same yearly use).*

**3.3 Season strength is a staircase.** Scale the shape as $s_m(\lambda)=1+\lambda(s_m-1)$ ($\lambda=0$ is the label's
flat year, 1 the real one). Month $m$ drops under $\theta$ when $\lambda>(1-\theta/\bar q)/(1-s_m)$: February at
0.246, December 0.263, March 0.279, November 0.293, January 0.314, April 0.418. So the first plan is the cheapest
($G=0$) while $N\le4$ ($\lambda$ up to 0.314), $G=\$21$ when $N=5$, and $G\approx\$146$ from 0.418 to beyond 1.5. That
is why "season swing ±50%" moves the Houston gap by only $0.06 in the tornado (§5) while "flat vs. real season" moves it by the
full $146. That does not mean weather does not matter: one real weather year can put one more month under the line (§5).

**3.4 A curvature test that needs no AI.** For a simple plan, $\kappa=a(500)-3a(1000)+2a(2000)=0$ exactly (the $q$
terms cancel). The label's 0.1¢ rounding adds up to $0.05(1+3+2)=0.30$, and rounding each bill to the cent adds
$0.5(1/500+3/1000+2/2000)=0.003$. So **$|\kappa|>0.303$ (in practice $\ge0.4$, since printed $\kappa$ is a multiple of
0.1) proves a credit, fee or tier from the three printed numbers alone.** Houston's first plan: $\kappa=19.1-18.3+24.2=25.0$.

**3.5 Delivery charges cancel.** Adding the same $\Delta t$ ¢/kWh and $\Delta T$ $/month to every plan adds
$\Delta t\,U/100+12\Delta T$ to every $C_p$, so the order is unchanged (up to cent rounding: spread ≤ $0.06). This
holds for plans that pass delivery through at cost; 4 locked Houston plans (2 in Dallas) leave out all or part of it, and
for them a tariff change is not passed on.

**3.6 When switching does not pay.** A home on plan A with $m$ months left, switching to the cheapest plan B, saves
$S(m)=\sum_{k<m}[B_A(q_k)-B_B(q_k)]$ and pays exit fee $F(m)$ (flat, or per remaining month). Switch iff $S(m)>F(m)$.
Because monthly savings change sign with the seasons, **there is no shortcut like $m>F/\bar S$: more months left can
turn a "yes" into a "no".** Leaving Houston's first plan in January (fee $75), the running saving is $97.04 after 9
months but $46.32 after 10, because in October (1,094 kWh) the $125 credit makes the first plan $50.72 cheaper. So it
pays with 2–9, 11 or 12 months left, not 10. 7 of 95 locked Houston plans (8 of 93 in Dallas) flip like this.

## 4. Validation

**V0 – same numbers as the earlier app.** The new Python model reproduces every number Wattch's TypeScript code
computes: 948/948 label averages, 3,348/3,348 yearly costs, 24/24 gaps and best plans, max difference $0.00
(`crosscheck/`). This checks transcription, not truth: both were written with AI help (§9).

**V1 – the label's own numbers.** For each plan the label prints $a(500), a(1000), a(2000)$. A perfect model,
unrounded, lands within ±0.05¢ of each printed value.

| Check (verified plans) | n | MAE ¢/kWh [95%] | max ¢ | within ±0.05¢ [95%] | within ±0.11¢ |
|---|---|---|---|---|---|
| V1 Houston, printed value as read by the AI reader | 471 | 0.0275 [0.0258–0.0292] | 0.077 | 97.2% [94.9–99.2] | 100% |
| V1 Dallas | 456 | 0.0270 [0.0251–0.0289] | 0.050 | 100% | 100% |
| V1 pooled | 927 | **0.0272** [0.0260–0.0285] | 0.077 | **98.6%** [97.4–99.6] | 100% |
| V2 Houston, printed value read by my regex (no AI) | 417 | 0.0276 [0.0261–0.0292] | 0.054 | 98.8% [97.6–99.8] | 100% |
| V2 Dallas (one regex misread, plan 36329) | 405 | 0.0381 [0.0266–0.0595] | 2.34 | 99.3% [97.8–100] | 99.3% |
| V2 pooled | 822 | 0.0328 [0.0269–0.0434] | 2.34 | 99.0% [98.1–99.8] | 99.6% |
| V3 Houston, the state site's own list (separate source) | 471 | 0.0307 [0.0275–0.0346] | 0.34 | 95.1% [91.9–97.9] | 98.3% |
| V3 Dallas | 456 | 0.0438 [0.0299–0.0641] | 1.23 | 96.1% [92.8–98.7] | 96.1% |

The intervals resample whole plans 10,000 times, because the three prices on one label share the same terms. These are
all the plans listed that day, so an interval is a guide to other labels like these, and V1 still passes by
construction. No number was fitted by regression, but the printed prices did guide the reading. When a first read did not
give them back, the AI reader got one retry with the mismatch shown. For 61 of the 309 verified plans (31 Houston, 30
Dallas), whose own delivery charge was missing, the code tried up to three charges printed on other labels and kept one
that matched. One Dallas misread (plan 17263) was corrected by code and kept for the same reason. So the V1 and V2 errors are partly in-sample: they show the terms fit the printed prices, not how well a new
label would be read.

In dollars, the monthly bill is off by $0.33 on average (max $1.50 at 2,000 kWh); most of that is the label's own
rounding (±0.05¢ at 2,000 kWh is ±$1.00). The regex agrees with the AI reader on all 417 Houston points it could read
(139 of 157 plans). **Honest caveat:** "verified" is Wattch's pass rule (all three points within 0.11¢), so V1 cannot
fail on verified plans. V2 can, and its value is the *size* of the residuals: it shows the AI did not misread them.
Only V3 is a different source, and not for every plan: on 24 SoFed and Ranchero form labels (12 per city) the code used the
state list's three prices to find the numbers in the label text.

| Where the model and a label differ | Plans (points) | Size | Why |
|---|---|---|---|
| V1 Houston, SoFed and Ranchero | 3 (8) | 0.05–0.08¢ high | These labels don't print the delivery charge |
| V1 Houston, Constellation at 2,000 kWh | 5 (5) | 0.054¢ low | My guess, not confirmed: another delivery tariff date |
| V2 Dallas, plan 36329 | 1 (3) | up to 2.34¢ | The regex misread a 4-column label |
| Failed the check, Houston: never ranked | 2 (6) | MAE 0.91¢ | Label terms don't give back the printed prices |
| Failed the check, Dallas: never ranked | 5 (15) | MAE 1.60¢, max 3.44¢ | Same |
| Label not read: never ranked | 13 Houston, 13 Dallas | – | No terms to check |

Of the plans that could be read, 157 of 159 passed in Houston (98.7%, 95% interval 95.5–99.7) and 152 of 157 in Dallas
(96.8%, 92.8–98.6). By point it is 472 of 477 (98.95%) and 458 of 471 (97.24%) within 0.11¢.

**Baseline: just ask an AI.** Would a shopper do as well by handing the label to an AI? I gave `claude-haiku-5-5` the full
label text of all 190 plans with a 12-month lock (96 Houston, 94 Dallas), the base case's 12 monthly kWh and one plain
question. The prompt and the scoring rules were saved before the first label was sent (`data/plain_ai/PLAN.md`). The reference
is this model's yearly cost, which is checked against printed prices, not real bills.

| Way to get a plan's yearly cost | Within 1% of the model [95%] | Within 5% | Median error | Extra yearly cost of the plan it calls cheapest, Houston / Dallas |
|---|---|---|---|---|
| Plain AI | 163 of 190, 85.8% [80.1–90.0] | 168, 88.4% [83.1–92.2] | $0.01 | **$24.65 / $20.71** |
| 12 × the 1,100 kWh bill | 169 of 190, 88.9% [83.7–92.7] | 169, 88.9% [83.7–92.7] | $0.20 | $146.21 / $253.85 |
| Lowest advertised 1,000 kWh price | names a plan, not a cost | – | – | $146.21 / $253.85 |
| *Split fixed in advance:* plain AI, 31 plans with a credit, fee, tier or time-of-use hours | 26 of 31, 83.9% [67.4–92.9] | 28, 90.3% [75.1–96.7] | $0.01 | |
| 12 × the 1,100 kWh bill, same 31 plans | 10 of 31, 32.3% [18.6–49.9] | 10, 32.3% [18.6–49.9] | $245.37 | |
| Plain AI, the 159 straight-line plans | 137 of 159, 86.2% [79.9–90.7] | 140, 88.1% [82.1–92.2] | $0.01 | |
| 12 × the 1,100 kWh bill, same 159 plans | 159 of 159, 100% [97.6–100] | 159, 100% [97.6–100] | $0.19 | |

Every reply had a usable answer. **The plain AI does well** (within 1%: 81 of 96 in Houston, 82 of 94 in Dallas). It
prices the year's total use and counts the months that earn the credit, so it gets Houston's first plan to the cent
($1,703.24), and its pick costs far less than either simple rule's. Over all plans its share within 1% is close to that of 12
flat months, but that hides the split: flat months are right on every straight-line plan and wrong on most plans with a
credit, fee, tier or time-of-use hours, and the cliffs this paper is about are among those. The AI holds up on both.

Of its 27 misses beyond 1%, 19 are too low by exactly the delivery charge ($924.80 a year in Houston, $955.34 in Dallas):
40 of the 190 labels don't give that charge, and the reply left it out. Three count one credit month too few (all three
skip October, 1,094 kWh). Two leave out a $5 monthly autopay credit that this model counts, which is a different
assumption, not an error. Three misread labels whose text came out of the PDF garbled or incomplete. In both cities its
"cheapest" plan is one of the 40, so it was chosen on a price that is too low (Houston: by $804.93).

After reading the replies I split them by that charge. This split was not in the rules I fixed first. On the 150 labels
that print the charge or build it into the price, the plain AI is within 1% on 145 (96.7% [92.4–98.6]; 12 flat months: 133,
88.7%), and its cheapest plan is the model's cheapest in both cities. (Two of the 150, plans 31494 and 31495, name no charge; without
them it is 143 of 148.) On the other 40 it is within 1% on 18 (45.0%); some of those replies worked the charge out from
the printed averages. So for one complete label and one home, asking an AI is a good method. This model fills in the
delivery charge where the label leaves it out, and adds what one answer can't give: the breakeven rule, every usage level and the switching
rule. Limits: one AI model, one prompt, one run, so I did not measure how much its answers vary; it saw text taken from the
PDFs, not the PDFs; and these labels were seen while this model was being built, so it is not a held-out test.

**Curvature check (κ, §3.4).** Using printed numbers only:

| Source | κ proves structure, AI found it | κ proves it, AI said simple | AI found structure κ can't see | both simple |
|---|---|---|---|---|
| Houston, regex | 10 | 0 | 5 | 124 (18 unreadable) |
| Houston, state list | 12 | 1 (36760: list says 18.5¢, label 18.2¢) | 5 | 139 |
| Dallas, regex | 9 | 1 (36329, the regex misread) | 5 | 120 (17 unreadable) |
| Dallas, state list | 11 | 0 | 5 | 136 |

Using the label's own printed numbers, the AI reader never missed a cliff that $\kappa$ proves (Dallas: 0 again,
once the one regex misread, 36329, is set aside). The 5 "can't see" plans have structure whose
effect at 500/1,000/2,000 is under the rounding bound.

**Credit thresholds (no AI).** $\kappa$ proves a cliff exists but not where. A regex finds all 26 credit thresholds the
AI read (14 Houston, 12 Dallas) in the raw label text and reads the words beside them. 20 match the model's
"$q\ge$ threshold". Six give the credit only above the stored number ("exceeds", "greater than", ">"; Houston's first
plan: "exceeds 999 kWh"), so the model gives the credit one kWh early in a month of exactly that use. No base-case month sits on a threshold. Re-running the usage
sweep with the strict reading changes one reported point: Dallas locked plans at 1,475 kWh/month, gap $0 instead of
$118.75. On the every-kWh sweep (§5, Houston locked plans) it moves 5 of 551 levels, including the low point: at
1,004 kWh one month lands on exactly 999 kWh. The first plan's range becomes $68.95 to $293.83 instead of $68.02 to
$292.14, and the plan chosen at 1,100 kWh still never loses more than $9.72.

![Figure 2](charts/2-tornado-houston-locked12.png)
*Figure 2. What moves the $146.21 gap (Houston, 12-month-locked plans). Bars under $1 are listed under the chart.*

## 5. Sensitivity

**Tornado (Figure 2).** The energy price is the biggest lever (±10% → $56.61 to $235.84); §3.2 predicts it within 2
cents, since it scales the 6.79¢ energy difference: $\pm0.1\times0.0679\times13{,}199=\pm\$89.62$ ($56.59 / $235.83).
Next, the flat label year ($0) vs. the real year ($146.21). Then the kind of home: at the same 1,100 kWh, a home on
ERCOT's high-winter profile (winter use high compared with spring and fall, as with electric heat; ERCOT's usage class,
not a measured heating type) has one fewer month at 999 kWh or less, so its gap is $21.29 ($D(5)=21.21$ plus
rounding); low-winter alone is $146.30. **The $21.29 is fragile:** at ERCOT's own relative level for that group
(1,049.21 kWh, about 5% less) October drops to 968 kWh and the gap is $104.93; at 900 kWh it is $238.47, and at
1,146 kWh the first plan is already the cheapest. Weighting each home type at its own level gives $146.22, close to the
headline. (The 74% is Houston; in Dallas 35% of homes are low-winter, and the two profiles give $128.72 and $3.86 at
1,100 kWh.) Usage ±25% gives
$181.99 / $245.39 at the two ends: less use puts more months at 999 kWh or less, more use makes the 6.79¢ difference cost
more. In between the gap is not smooth (Figure 4). Five inputs move it by under $0.10: season swing ×0.5/×1.5 ($146.27, §3.3; in Dallas ×0.5 gives $0.00 and ×1.5 $253.81), delivery ¢ and $ (§3.5), autopay
credits (neither decisive plan has one), and putting every plan on one delivery tariff (best plan unchanged).

**Guessing your usage wrong (Figure 3).** If a Houston home picks the best plan for 1,100 kWh but really uses ±10–25% more or
less, its regret (extra cost vs. the true best) is at most $9.72 (Houston). At ±50% it is $26.48 / $155.59. Dallas is
much less forgiving: there the same pick can lose up to $187.09 (at 1,174 kWh, 7% more). The first plan's
regret is $146–$245 at the five levels tested within ±25%, but **$68.02 to $292.14 across every whole kWh level
between them** (825–1,375 kWh; lowest at 1,004, highest at 1,279; Figure 4), and $475 at −50%; at +50% (no month under
999 kWh) it is the best plan. The plan picked at 1,100 kWh stays at or under $9.72 at every one of those 551 levels.
True Value 12 is also the minimax-regret plan over ±50%.

![Figure 3](charts/3-regret-usage-error.png)
*Figure 3. Regret when usage differs from the 1,100 kWh guess, three ways to choose (Houston, locked plans).*

![Figure 4](charts/6-usage-sweep-every-kwh.png)
*Figure 4. The same regret at every whole kWh from 825 to 1,375. Each drop is one more month crossing 999 kWh.*

**Other shapes.** Houston gap by shape: low-winter profile $146.30, high-winter $21.29, EIA statewide $146.29, Dallas
shape $271.39, flat $0. The best plan is the same under all five real shapes. **Weather year.** Run one year at a time (same 1,100 kWh average, same home mix), the Houston gap is $271.34 in 2023
(October falls to 990 kWh, so 7 months are at 999 kWh or less), $146.27 in 2024 and $146.35 in 2025. In Dallas it is
$253.58, $128.65 and $3.72. A single year can move the gap by putting one more month just under the line; it is the same
staircase as §3.3. (Each year's shape is that year's mix divided by its own mean; the stored shape is the mean of the
three, to 4 decimals.) **Usage bands** where the first plan costs
nothing extra: average about 1,500 to 1,825 kWh/month in the 25 kWh sweep; checked at every whole kWh, exactly 1,489 to
1,840 (Houston). **Price drift:** between the Nov 16 and Dec 21 reads, 71 of 78
locked plans in both reads changed yearly cost; 62 changed their own price (the rest only moved with CenterPoint's
delivery rate, 6.5333 → 6.5611¢). The gap moved from $207.82 to $146.21. **Margin:** the #1 plan loses #1 after a
1.11% rise in its energy price; #2 and #3 are tied at $1,564.07. **Ties for "first":** "first" is the lowest
printed 1,000 kWh price in the state's CSV, sorted by me; I did not record the live site's order. In Dallas two locked
plans tie at 6.2¢ / 19.1¢; if the site showed 36373 first instead of 33364 the gap would be $258.53, not $253.85.

**All plans, including 3-month prices** (the earlier app's view): the gap is $372.08 (first plan #69 of 142) because
the cheapest plan has a 3-month price; the first plan wins only if $N\le3$. Dallas: $529.93 (#105 of 137).

## 6. Decision supported

**Headline (measured, with a baseline).** Baseline = the plan with the lowest 1,000 kWh price on Power to Choose's list. A home using 1,100 kWh a
month on average, with Houston's seasons (the 2023–25 average), pays **$146.21 a year more** on it than on the cheapest 12-month-locked plan
($1,703.24 vs. $1,557.03; it ranks #29 of 96). It is the mean of three weather years: 2023 alone gives $271.34, 2024
$146.27, 2025 $146.35. For a home using 5% more or less it is $101.60 to $191.11 (Figure 4); at the Texas average of
1,117 kWh it is $160.19. It is the answer for the mixed Houston home: low-winter homes alone (74%) give $146.30, and a
home on ERCOT's high-winter profile gives $21.29 at the same usage (fragile, §5). It is not the worst pick: at this usage the middle plan costs $58.82 more than the first
plan, so the $146.21 is the distance to the best plan. A home on ERCOT's own Houston mix pays $212.67 more.
The label's flat view says the gap is **$0.00**: "12 × the 1,100 kWh bill" understates the first plan's year by $749.84,
while for 85 of 96 locked plans that shortcut is off by under $1.

**Rules a shopper can use.**
1. Compute $\kappa$ from the three printed prices. If $|\kappa|\ge0.4$, the plan has a cliff; read the threshold.
2. From last year's bills, count months at the threshold or below ($N$; for Houston's first plan, months at 999 kWh or
   less) and total kWh ($U$). Houston's first plan is worth
   it only if $N\le(1500-0.0679U)/125$: 4 months at 13,199 kWh, 2 at 17,400.
3. Compare only plans locked for your whole horizon; a 3-month price makes a one-year ranking unfair.
4. Before switching, add up the month-by-month savings for the months you actually have left; don't scale an average.
   Leaving the first plan in January pays with 2–9, 11 or 12 months left (not 10); in April or May only with 11–12.
   Across 95 locked plans, switching to the best pays for 19% with 6 months left, 42% with 9, 39% with 10, 53% with
   12; for 44 it never pays within 12 months.

## 7. Limits

Taxes and city fees are left out. Season shapes are the mean of ERCOT's modeled load profiles for 2023, 2024 and 2025,
not one home's meter, and one home size per run; one weather year can move the gap (§5). The home mix uses ERCOT's
profile type counts (Nov 2, 2026 file; `data/README.md`). Time-of-use plans use the label's assumed shares. Prices drift month to month (§5); this is one
snapshot. 13 Houston labels could not be read and 2 failed the check; variable-rate and prepaid plans are not
ranked. The AI reader could miss structure whose effect hides under the rounding bound (5 plans in §4). Small-commercial
averages printed on 13 labels use different delivery tariffs that are not in my data, so I did not use them as an
extra test. Switching assumes the best plan stays on offer. Six labels give a credit only above the threshold ("exceeds",
"greater than", ">"; §4).
"First plan" is derived from the state CSV, not recorded from the live site.

**What is not validated.** No real customer bill or meter was checked. The three label points (500, 1,000 and
2,000 kWh) cannot see where the 999 line sits, so the wording was checked separately (§4). The usage side is compared
with only one other shape source (EIA statewide gives $146.29, §5), not with any home's meter.

## 8. Earlier work vs. this week

| Before Dec 20 2026 (earlier work, the Wattch app) | Dec 20–27 2026 (new for this event) |
|---|---|
| Wattch web app (started Nov 15): label reader pipeline, TypeScript bill and ranking code, cliff charts | This Python model (`model/`), written from the label rules, matched to Wattch to the cent (V0) |
| Data pipeline; the Dec 21 re-read of every label was run by that same earlier pipeline | Frozen copies of that data with sha256 and sources (`data/README.md`) |
| One headline: $372 (all plans, 1,100 kWh) | 12-month-locked plan set; the $146.21 headline; Dallas |
| | Closed forms §3.1–3.6 (envelope, cliff rule, staircase, κ test, delivery cancellation, switching rule) |
| | Validation V1–V3 with error stats; κ test; no-AI threshold wording check; residual outliers |
| | Sensitivity: tornado, usage regret, shapes, weather years, home profiles, drift, margin; breakeven and switching |
| | Intervals by plan; the plain-AI baseline, with its prompt and rules saved before the first label was sent |
| | 46 unit tests, `run.py`, CSV outputs, 6 charts, this paper, the notebook and the spreadsheet |

The data copy and cross-check use Wattch as it stood at commit `5c88145` (Dec 22). Wattch is also being changed for a
different event; none of that app work is claimed here.

## 9. AI use and how it was checked

I built this with Claude Code (an AI coding agent) writing the Python model, tests, charts, the notebook, the
spreadsheet, the captions-only video, the Devpost text and a first draft of this paper; the earlier Wattch pipeline used an AI model (`claude-haiku-5-5`) to read label PDFs.
The same AI model is also the baseline in §4: it answered one question about each of 190 labels, in one run that cost
$0.14. Claude Code wrote that prompt, the asking script and the scoring; every raw reply is in
`data/plain_ai/replies.jsonl`, and none of its answers is used in the model. Checks: 46 unit tests,
including bills worked by hand; every printed label number vs. the model (V1–V3), with V2 and the threshold check using
no AI at all; closed forms vs. the full model; and every number here traced to `outputs/results.json` from one command.
**Run time.** `python3 run.py` takes 26.9 seconds (median of 5 runs after a warm-up, slowest 48.9 while other jobs ran) on an Apple M1,
with the six charts. It needs no network and no key; the saved replies are only scored.

A second, separate AI agent re-ran the code and checked the paper; it found a wrong switching rule, a cutoff stated for
one usage level only, and several overclaims. I fixed those in the code and text, and added tests for them. A third one,
also separate, recomputed the plain-AI numbers from the raw replies. The numbers matched, but it found a false sentence (that the
printed prices were used only to check) and a planned split I had left out of the text; both are fixed in §4.

## 10. Sources

Each link was opened Dec 23, 2026.

- Plan list and labels: Power to Choose, https://www.powertochoose.org (plan data read Dec 21, 2026)
- How the site has been described as showing plans: Giberson, 2015, https://www.knowledgeproblem.com/p/gaming-the-rankings-on-the-texas-power-to-choose-website
- Label rule (averages at 500, 1,000 and 2,000 kWh, "rounded to the nearest one-tenth of one cent"): 16 TAC 25.475(g)(2)(C), https://www.law.cornell.edu/regulations/texas/16-Tex-Admin-Code-SS-25-475
- Season shapes: ERCOT load profiles, https://www.ercot.com/mktinfo/loadprofile/alp
- Home mix (74% low-winter in Houston, 35% in Dallas): ERCOT "Profile Type Counts" (file "Profile Type Counts 20261102.xlsx"), https://www.ercot.com/files/docs/2021/10/21/Profile_Type_Counts.zip, linked from https://www.ercot.com/mktinfo/loadprofile
- Texas average use, 1,117 kWh a month, 2023-25 (my sum from EIA's sheet is 1,116.8): EIA-861M, https://www.eia.gov/electricity/data/eia861m/
- Earlier work: RateKit, https://github.com/jacobsaenger/ratekit
