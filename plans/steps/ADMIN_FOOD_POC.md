# Food talk in administrative sources: proof of concept (2 Dec 2026)

## Question (Rik)

Is there more talk about food in some administrative sources than in others?

## Scope (Rik, 2 Dec 2026)

- Two sources only:
  - the Heinsius letters (Dutch, c. 1702–1720), all 10,648;
  - the States General resolutions (`republic_ner_matching/data.bak/resolutions_flat.parquet`, 692,156 rows,
    1577–1795).
- Resolutions split by decade, 2,000 sampled per decade (seed 20261202).
- Unit: one letter or one resolution. That is the natural denominator: what share of the business touches
  food.

## Method

- Routing as decided 18 Nov (TRIANGULATION.md T8): these are not recipe books, so verb route only (a food word
  with a verb nearby), noun-centred. Regime `ADMIN_TRADE` for the restricted-term scopes.
- Documents over 20k characters are cut at whitespace before matching (some "resolutions" run to 324k
  characters; matching on one piece that size took over an hour). At most a verb–food pair straddling a
  cut is lost.
- Script: `scripts/admin_food_poc.py` (`harvest`, `words`, `estimate`).

## Steps and gates

1. **Harvest (regex, no LLM).** Output `admin_food_poc_kwic_inputs`, `admin_food_poc_doc_counts`.
2. **Word check (Rik).** `docs/evidence/admin_food_poc/word_check.xlsx`. The probe showed false hits that
   differ by source:
   - Heinsius: *geit* (OCR for *gelt*), *Hop* and *Hamel Bruynincx* (envoys), *most* (*moest*);
   - resolutions: *orange* (the Prince), *munte* and *specien* (coins), *vlote* (fleet).
   Verdict per word: food / not food / both. "Not food" is dropped in these sources only.
3. **Cost estimate (gate G2).** `docs/evidence/admin_food_poc/estimate.md`. Rik approves before any LLM run.
4. **Annotate** the rows left after the word check (local Ollama, as in the routed run).
5. **Precision reading per source** (~50 passages each). Rates are only comparable after each source's own
   precision is read (17 Nov lesson: the false-hit rate differs per source).
6. **Report:** food frames per million words and the share of documents with a food frame, per source and,
   for the resolutions, per decade, with confidence intervals.

## Harvest result (2 Dec 2026, regex only)

- 56,648 documents (10,648 letters, 46,000 resolutions), 17 min. 1,829 passages; 43% are false hits on the
  provisional list (`PROVISIONAL_NOT_FOOD` in the script). Report: `docs/evidence/admin_food_poc/report.html`.
- 1700s–1710s, provisional cleaning: Heinsius 65.9 vs resolutions 42.4 passages per million words. Resolutions
  peak at ~180–210 per million words in the 1580s–1620s and sit around 40–80 after 1640.
- **The verb filter barely filters here:** selecting verbs are mostly generic (*hebben* 334, *heeft* 184,
  *brengen* 107, *houden* 63, *voeren* 50); *sout*/*zout* select themselves (*zouten* is in the verb list). In
  these sources the verb route is close to counting every food word.
- **Food here is mostly a commodity** (salt duties, rye exports, oxen imports). None of the four frames is
  trade, so the LLM is likely to call much of it no frame. **Open for Rik before the LLM run:** does trade
  count as food talk for this question? If yes, the LLM run is the wrong instrument and a word-level count
  with a precision reading may be enough.

## Decision and meal-word result (Rik, 2 Dec 2026)

- **Trade does not count.** Food talk = meals and eating occasions ("maaltijd, noenmaal, prandium"). The verb-route
  harvest above is kept for reference only; no LLM run on it.
- `scripts/admin_food_poc.py meals` / `meals-report` → `docs/evidence/admin_food_poc/meals.html`. Regex on the same
  documents; words read in context, traps counted apart (`MEAL_WORDS`, `TRAP_IN_SOURCE`).
- **1700s–1710s: Heinsius 46.9 vs resolutions 2.7 meal mentions per million words** (1.5% of letters, 0.05% of
  resolutions). 208 mentions in all letters, 39 in 46,000 sampled resolutions.
- In the letters meals are diplomacy (who dined with whom, talk "na de maeltijd"); in the resolutions they are costs
  and protocol (ceremonial dinners, a funeral meal).
- Traps: *prandium* is always the afternoon session in the resolutions (incl. HTR *port/posst prandium*);
  *noenmaal* does not occur; *aan tafel* in the resolutions is the assembly's or the Holy Ghost table; *collatie*
  (364 in the resolutions) is documents/benefices.
- **Next, if pursued:** Rik reads ~50 hits per source for precision; widen the lexicon (e.g. *feest*, *tractement*
  in its meal sense, French *dîner* in the French letters); the gap is a genre effect (narrating vs deciding), so a
  third source type (e.g. diaries, travel accounts) would show where letters sit.

## Five sources (Rik, 3 Dec 2026: "add the french letters too and do a sample for the literature and travel of the dbnl corpus")

- Added: Heinsius French letters (all 7,180; own French lexicon: dîner, souper, déjeuner, repas, festin, banquet,
  à table); DBNL literature (prose, drama, poetry; 25 works per half-century 1600–1899, seed 20261202) and DBNL travel
  (all 44 works: KB GGC travel subject, or a prose/non-fiction title naming a journey; poetry and drama excluded;
  includes fictional journeys).
- **Both Heinsius files are UTF-7** (`pr+AOk-sent`); now decoded before matching (line numbering unchanged).
- Counted apart in addition: *avondmaal* (Lord's/Last Supper about as often as supper in DBNL), French *manger*
  (troops "eating the country"), *après-dînée* (afternoon), French *collation*.
- **Result, 1650–1799, meal mentions per million words (95% bootstrap over documents):** resolutions 4.9 (2.9–7.2),
  Heinsius Dutch 46.8 (38–56), Heinsius French 56.9 (46–68), DBNL literature 124 (87–165), DBNL travel 197 (162–285).
  A ladder from deciding to narrating; letter language barely matters.
- Bootstrap, not Poisson, because a DBNL work is a whole book and mentions cluster within it (17 travel works in the
  window; Witsen's *Noord en Oost Tartarye* 1705, 750k words, weighs heavily).
- `meals` now writes `admin_food_poc_meal_docs` (denominators for all five sources); report `meals.html`.

## Caveats known in advance

- The two sources do not overlap in time much (letters c. 1702–1720; resolutions 1577–1795). The fair
  comparison is Heinsius against the resolutions of the 1700s and 1710s.
- Letters are about twice as long as resolutions, so per-document shares and per-word rates can rank the two
  differently. Report both.
- HTR and OCR noise differ between the sources and can hide food words differently.

## Separate track (Rik, 4 Dec 2026)

- The administrative sources were added **on purpose**, on the suspicion that their contexts differ from recipe
  and household works. Confirmed: **food as such is not in them, meals are** (food appears as commodity/trade,
  which does not count; the food talk is meals and eating occasions).
- So this is **a separate track**, not a sub-case of the food pipeline: its unit is the meal (an occasion: who
  eats with whom, when, at whose cost), not the food item. It merits **comparison across source types**: the
  ladder resolutions 4.9 → letters ~50 → literature 124 → travel 197 meal mentions per million words (1650–1799)
  is the first result; cookbooks, diaries or newspapers would place the other ends.
- Consequence for the long-tail track (`LONG_TAIL.md`): contexts learned in recipe works will not transfer to
  these sources; "broaden to other genres" means a different object, not just more text.
- Open: Rik's precision reading of the meal hits per source (~50 each) before rates are compared further.

### Mode of communication, not genre (Rik, 4 Dec 2026)

- The sources convey a **mode of communication** more than a genre: deciding/recording (resolutions), reporting
  (letters), narrating (literature, travel), instructing (recipe and household works). The meal ladder reads as a
  ladder of modes ("from deciding to narrating"), not of genres.
- Mode predicts the object: instructing handles items (ingredients, dishes), narrating has occasions (meals),
  deciding has costs and protocol.
- **Hypothesis (Claude), doubted by Rik, unproven:** mode may change within a work (a letter narrates a dinner
  then reports business) and so belong to the passage, while the text regime
  (`trifecta_annotation/text_regime.py`) is set per work. Rik's default: mode belongs to the work.
- To prove it, mode must vary more within works than a per-work label can absorb: label a sample of passages
  per work by mode and compare within-work with between-work variation. If most works are one mode, per-work stays.
  Not started.
