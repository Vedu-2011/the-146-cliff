# Plain-AI baseline: rules fixed before the first call

Question: how close does an AI model get to a plan's yearly cost if I just hand it the label and ask?

**Plans.** Every ranked plan with a 12-month price lock in Houston (96) and Dallas (94), from the Dec 22, 2026 snapshot.
All 190 have saved label text. None is left out.

**Prompt.** One prompt, in `prompt.txt`, the same for all plans: the full saved label text, the 12 monthly kWh of the
base case for that city, and the question. No system prompt, no answer format beyond the last line, no hint about
credits, fees or seasons.

**Model.** `claude-haiku-5-5`, the same model that read the labels for Wattch. Default settings (its thinking is on by
default, at medium effort), at most 16,000 tokens per reply. One reply per plan, one run. Asked through the paid API,
four at a time. Before this file was committed I made one tiny call ("What is 2 + 2?") to check the key; no label was sent.

**Repeats.** Only network trouble is retried. A saved reply is never asked again, whatever it says. The run stops
before $2.00.

**Reading the answer.** The number after the last `ANSWER:` in the reply (`parse_answer` in `model/baseline.py`). No
such number means "no usable answer". It counts as a miss in the shares, is left out of the median error, and that plan
cannot be picked.

**Reference.** This model's yearly cost for the same 12 months. The model is checked against the prices printed on the
labels, not against real bills.

**Scores**, for each city and both together:
1. how many replies have no usable answer;
2. share of plans within 1% and within 5% of the reference, with 95% Wilson intervals, out of all plans asked;
3. median error in dollars (size, not sign);
4. the extra yearly cost of the plan the AI calls cheapest, over the cheapest plan in the model. Ties go by company
   name, then plan number, as in the rest of the model.

Second look, also fixed now: the same scores for plans whose bill has a step (a usage credit, a usage fee, a second
price tier or time-of-use hours) and for plans whose bill is a straight line.

**Beside it.** Two rules already in the paper: the lowest advertised 1,000 kWh price (score 4 only, since it names a
plan and not a yearly cost), and 12 x the bill at 1,100 kWh, worked out by this model's own bill equation (all scores).

**What this is not.** The model was built while looking at these same labels, so this is not a held-out test. It is one
AI model, one prompt and one run. I report the result whichever way it goes, and this file and `prompt.txt` do not
change after the first call.
