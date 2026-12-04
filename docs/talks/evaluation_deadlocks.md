# Evaluation deadlocks: two slides

Short talk. Two slides, plus speaker notes and sources for every number.

---

## Slide 1: The deadlock — when the yardstick shares the blind spot

**Nine fixes, three series, all failed**
- Step C (qualia extraction): bigger model, grounding, BERT span extraction, mBERT/XLM-R, retrieval, frame-selective
- Step B (PRESERVING vs CURE): few-shots ×2, two-stage classifier
- All of them used the sentence window as the unit, *and so did the gold that scored them*

**Why it couldn't move**
- 71% of 3,326 recipes name their goal in the title, never in the body
- Gold built on sentences can't reward a method that looks at titles

**Numbers that lied along the way**
- 0.59 exact match → 0.045 on real answers (empty fields scored as hits)
- 0.36 → ~0.05 for Dutch (dev set 70% English)
- "Reachability" could only go up as the word list grew (it measured proximity, not meaning)

> More gold of the same kind would have deepened the deadlock.

---

## Slide 2: The way out — evaluating without new gold

**Ask what the failures share, not which one scores best** → the unit, not the method

**Triangulate:** two independent routes to the same frame (food word, verb)

| frames read by hand | right (95% CI) |
|---|---|
| food word, recipe books | 93% (78–98) |
| food word, other genres | 33% (22–46) |
| verb nearby, other genres | 72% (62–80) |

→ Routing per genre. Full run: 17,617 frames from 93 works

**Rules that kept us honest**
- Gates written down *before* running
- Say what a filter replaces (recall 0.752: bad compared with keeping everything, good compared with discarding everything)
- Disagreement ≠ error: two windows can each be right about a different sentence
- The diagnosis was hindsight; its prediction (a two-level cascade) is still untested

---

## Speaker notes

**Slide 1 (~2 min).** Each fix was a reasonable idea and each was measured properly against the gold we had. The shared problem was that the unit (a keyword-in-context window around one sentence) was built into the input format of every step and into the gold. So the evaluation could not tell us the unit was wrong. It could only tell us each fix didn't help. The false positives along the way (0.59, 0.36) show the other side of the deadlock: when nothing works, any number that does move looks like progress.

**Slide 2 (~2 min).** The break was a change of question. Instead of a tenth fix, we asked what the nine had in common. Then we evaluated without new gold. We used two independent routes to the same frames, and read samples by hand per genre with confidence intervals. The non-overlapping intervals (33% vs 72%) settled a decision that agreement scores never could. A domain reading also turned a "fix" into a design: in medical recipes CURE is the purpose of the entry and COOKING_CREATION is the procedure in the sentence. Both are right, at different levels. Close with the caveat: hindsight can't fail, so the claim stands only once the two-level cascade is tested.

---

## Sources

| claim | where |
|---|---|
| Nine attempts, shared unit | `plans/steps/TRIANGULATION.md` §2b (16 Nov 2026) |
| 71% of 3,326 recipes: goal in title only | `PLAN.md` §9e |
| 0.59 → 0.045 exact match | `PLAN.md` §9b |
| 0.36 blended, Dutch ~0.05–0.08 | `PLAN.md` §9b; memory `project_stepc_span_mbert_xlmr_comparison` |
| Reachability retracted | `plans/steps/TRIANGULATION.md`, "Retracted here (16 Nov 2026)" |
| 93% / 33% food-only precision | `TRIANGULATION.md` T8; `docs/evidence/triangulation_b/reading_v3d.xlsx` |
| 72% verb-route precision | `TRIANGULATION.md` T8; `reading_verb_v3f.xlsx` |
| Routing decision, 17,617 frames | `TRIANGULATION.md` T8; `docs/evidence/triangulation_b/report_routed.md` |
| Recall 0.752 and its counterfactual | `PLAN.md` §9i |
| Gates set in advance | `TRIANGULATION.md` §5 |
| Window effect (centring disagreements) | `TRIANGULATION.md` T8 |
| CURE = purpose, COOKING_CREATION = procedure | `TRIANGULATION.md` T3, handful result; `docs/evidence/heading_context/handful.md` |
| Hindsight caveat | `TRIANGULATION.md` §2b |
