# Gold repair: ingredients filed as eating, and cut-off contexts (4 Dec 2026)

Found while checking the long tail (`LONG_TAIL.md`, "The ingredient relation is in the TRIFECTA schema").
Rik: "you made the mistake, you fix it"; two agents (cheap and expensive) relabel, compare, plus a different
model on Ollama.

## Two import defects (`trifecta_annotation/adapters/inception_tsv.py`)

1. **INGR → INGESTION.** `INGR_Material_LU` (the Ingredients frame, "food is composed of") was treated as an
   INGESTION trigger, and `INGR_Food_Product` was filed as `INGESTION_Food_Patient`. Annotators put
   `INGR_Material_LU` on the food word itself, so every ingredient became INGESTION with itself as lexical unit.
   Same mapping in `gold_bio_export.py` and a `schemas.py` alias. Smaller misfilings in the same map: Cook →
   Method, `PR_Agent` → `PR_Medium`, `CURE_Patient` → `CURE_Food_Treatment` (now dropped: no field for them).
2. **Cut-off contexts.** WebAnno writes a multi-line sentence as consecutive `#Text=` lines; the parser started a
   new (empty) sentence at each, so tokens kept only the last line ("please; so serve it up."). Fixed: lines are
   joined, `sentence_id` keeps the old count so record IDs stay valid; escaped `\r` stripped.

Tests: `tests/test_inception_tsv_ingr.py` (5); full suite 366 passed after fix 1.

## Relabelling the affected gold rows (`scripts/fix_gold_ingr.py`)

- Affected: 383 gold rows (INCEpTION imports with frame INGESTION). 130 of them had a cut-off context (74 without
  the target at all); those were relabelled again with the full sentence (`*_v2.jsonl` override the first round).
- Sources: **re-derived** (human INCEpTION layers, fixed import code), **agent A** (Claude Haiku), **agent B**
  (Claude Opus), **qwen2.5-coder** and **gemma3:4b** on Ollama. Same instructions for agents and local models.
- Results: `docs/evidence/gold_ingr_fix/compare.md` (frames per source, pairwise agreement),
  `decisions.csv` (per row; column `rik_frame` for the disagreements).
- Agents agree with each other on 91%; with the re-derived human frame 68–69%. Local models agree less (qwen
  67–69% with the agents, gemma 58–62%; with each other 74%) and **almost never say NONE** (qwen 0, gemma 1 of
  383, vs 72–93 for the agents): they over-frame, as the July literary spot-check found for qwen. gemma also
  over-assigns PRESERVING (53).
- The re-derived human frame says NONE far more often (156) than the agents (~70–90): annotators marked the
  ingredient labels but often not the cooking verb. In a sample the agents' verbs (*warmed*, *added*, *make*) are
  right. Where agents and human layers agree on a frame, confidence is high.

## Applied (4 Dec)

- Rule: both agents agree → their frame; lexical unit and roles from agent B (Opus). Disagreements (34 rows) left
  unchanged, for Rik (`decisions.csv`, `rik_frame`; rerun `apply` after filling it).
- Also: `context_text` of every INCEpTION gold row replaced by its full raw sentence (674 rows changed).
- Backup: scratch `trifecta/gold_labelling.pre_ingr_fix_20261204.csv`. Re-imported `gold.parquet` / `gold.jsonl`.

| gold (1,674 rows) | before | after |
|---|---|---|
| INGESTION | 475 | 176 |
| COOKING_CREATION | 408 | 630 |
| NONE | 40 | 111 |
| CURE / PRESERVING | 171 / 287 | 177 / 287 |
| target not in its context | 494 | 16 |
| lexical unit = the food word | 155 | 69 |

## Not yet redone (stale until rerun)

- **Correction (4 Dec, evening):** the published gold evals are *not* affected. The October eval inputs (451
  rows) contain **no INCEpTION rows** (0 of the 299 rows whose gold frame changed), and the July baseline (157 rows,
  INGESTION F1 0.83) predates them. The earlier claim here and in `LONG_TAIL.md` ("INGESTION F1 measured largely on
  ingredient rows") was wrong. What used the INCEpTION rows directly: GijsBERT Step B training/dev, the Step C span
  export, the IAA-agreed gold.
- The weekend re-eval (`scripts/run_gold_reeval.sh`, no keep/drop sieve) is the first eval on all 1,674 gold rows,
  INCEpTION included. The comparison that isolates the repair: the same new predictions against new vs old gold
  (`scripts/gold_reeval_report.py`).
- Other products of the old import: `inception_annotations*.jsonl` silver (GijsBERT Step B training),
  `inception_nl_v2_iaa_agreed_gold.csv` / `inception_en_iaa_agreed_gold.csv` (Step C span export), BIO export.
- The DVC mirror of the gold CSV was already stale before this fix (changed 1 Dec); re-sync after Rik's check
  (`python -m data_io sync-mirrors`).

## Weekend re-eval result (run 4 Dec 17:27–19:44; `docs/evidence/gold_ingr_fix/reeval_report.html`)

- Same new predictions (1,674 rows): Step B **0.51 against old gold → 0.68 against repaired gold**; F1
  COOKING_CREATION 0.56 → 0.78, INGESTION 0.28 → 0.54; CURE/PRESERVING unchanged. Step C micro 0.15 → 0.21.
- Published evals unaffected, confirmed: old predictions 0.535 against both golds; the new run reproduces Step B
  on those 451 rows exactly (451/451, no cache: qwen at temperature 0 is deterministic for frame choice).
- Remaining errors: COOKING_CREATION over-predicted (820 vs 630), absorbing 110/287 PRESERVING and 73/111 NONE;
  NONE recall 0.21 (over-framing); INGESTION → NONE 38; 75 rows dropped at Step A.
- By frequency (lookup via the pipeline's own tools: alias index, normaliser, spelling key, Dutch plurals, English
  glossary, compound head; 942/1,381 rows matched vs 91 via the gold column): **the gold has only 16 rows below 100
  corpus occurrences, so it cannot measure long-tail performance.** No gradient over the bands that are present
  (Dutch 0.58–0.68); English targets ~0.2 higher (partly model-on-model). Unmatched: English words missing from the
  glossary (tomato, onion, chicken, egg), verb targets, generic words, 9 rows with target *van*.
