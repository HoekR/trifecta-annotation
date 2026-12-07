# One English+Dutch food tagger on the English approach; comparison with the Dutch cascade (5 Dec 2026)

## Context

Rik (5 Dec 2026): "a two sided compare of dutch and english approach: reconciling the english corpus to the
cascade, try and make one model for english and dutch on basis of the english approach."

- **English approach** (paper repo `~/develop/extracting-food-uses`, run in `~/develop/Trifecta-event`): MacBERTh
  fine-tuned with MaChAmp, one `seq_bio` task per frame layer (6 layers + `CURE__L1` for nesting), sentence level.
  Gold `data/english/gold_final.tsv`, 811 sentences / 44k tokens. 5-fold CV span micro-F1: **MacBERTh 0.782**,
  mBERT 0.748, lexical baseline 0.611 (`multitask_setting/multi_results/`). No INGESTION layer.
- **Dutch approach** (this repo): vocabulary-anchored harvest → LLM cascade A/B/C, scored with `run_eval`.
  Step B on the repaired gold: Dutch 0.57, English 0.70.
- **No Dutch BIO tagger has ever been trained.** Earlier Dutch encoder work was sequence classification (sieve,
  GysBERT Step B 62–67% vs qwen 75%) or QA span extraction (Dutch EM 0.05–0.26, failed on passage length).
  A sentence-level tagger avoids that failure by construction.
- Decision (Rik, 5 Dec): base = **XLM-R, adapted first** by continued pretraining on our historical NL+EN text.
  MacBERTh (EN) and GysBERT (NL), trained with the same recipe, are references: what does one model cost per language?
- Rik's caution, to be tested and not assumed: "an IOB approach does not generalise beyond the patterns in its
  annotated examples" (LONG_TAIL.md). Step 6 tests exactly that.

Record in repo: `plans/steps/ONE_TAGGER.md` + PLAN.md row (plans in repo, not memory).

## Steps

### 0. Reproduce the English baseline first (sanity gate)
Retrain MacBERTh with the paper's own code and folds (`extracting-food-uses/multitask_setting/machamp_cv/`:
`make_folds.py`, `run_cv.py`, `biocv.py`, `recompose_predictions.py`, `evaluate_cv.py`, `patch_machamp.py`) on
`gold_final.tsv`. Target: micro-F1 0.78 ± 0.02. Check MaChAmp runs on MPS; if not, the paper's HF alternative
`multiclass_real/run_hf_multiclass.py` structure becomes the trainer (one head per layer). No model file needed from
the authors. Nothing else starts until this reproduces.

### 1. Dutch BIO data from the raw INCEpTION exports (not from the gold CSV)
- New `trifecta_annotation/adapters/inception_bio.py` + `scripts/inception_to_bio.py`: reuse `parse_webanno_tsv`
  (`adapters/inception_tsv.py`, multi-line fix included) and write the paper's column layout directly from the
  token spans: multi-token spans kept, nesting with `|` as in `gold_final.tsv`. This avoids `gold_bio_export.py`'s
  literal-match loss.
- Label mapping (one table, `docs/LABEL_MAPPING_EN_NL.md` extended): Dutch extras folded into the English scheme
  where the English scheme has the slot; **INGR_Material → COOKING_CREATION_Food_Material** (*overturned 5 Dec, see Step 1 result: INGR gets its own column*) (the English scheme's
  ingredient slot), so the thousands of ingredient spans come back instead of being dropped; an **INGESTION**
  7th layer kept (extended7) and trained as its own task (English simply has no examples).
- Sources: NL export (57 files, `<scratch>/inception_nl/export_20260703`) and the EN INCEpTION export (81 files)
  as extra English data next to `gold_final.tsv`. Annotator choice: IAA-curated where available, else one fixed
  annotator per document; report agreement per layer (the Dutch effort stopped on low IAA: that is the noise floor).
- Output on scratch, manifest names `bio_nl_inception`, `bio_en_inception`; stats: sentences, tokens, spans per label.
- **Gate (Rik):** counts per layer per language. If Dutch is too thin for a layer (< ~100 spans), step 3 adds
  silver: cascade annotations grounded to BIO (`gold_bio_export` mapping run on predictions, literal spans only,
  marked silver, never in test).

### 2. Adapt XLM-R to historical NL+EN (continued MLM pretraining)
- Corpus builder `scripts/dapt_corpus.py`: Dutch = DBNL XML sweep texts, KB cookbooks (Gutenberg text where it
  exists, e.g. Visser), LDK, colonial books, `gutenberg_nl` (183 texts, fetched); English = the 77 event works
  (fetch full texts: TWO_SIDED_VOCAB step 2) + English Gutenberg cookery/medicine/travel. Language-balanced by
  sampling; dedup; held-out 1% per language. Token budget set after counting (aim 50–100M tokens).
- `scripts/dapt_xlmr.py`: HF `AutoModelForMaskedLM`, `xlm-roberta-base`, keep the tokenizer, 1 epoch, MPS,
  checkpoints + flushed progress prints + `run_progress.py` notification. Estimate printed before start;
  if > one night locally, ask Rik before using Lyceum (credit reserved for Delpher).
- Check: held-out MLM loss per language before/after; must drop on both.

### 3. Train the tagger (the English recipe, four bases, three training sets)
- Same fold machinery as step 0; English folds = the paper's folds (so English numbers compare with 0.782);
  Dutch folds by document (no document in two folds).
- Bases: **XLM-R-adapted** (the one model), XLM-R plain (what adaptation buys), MacBERTh (EN reference),
  GysBERT (NL reference).
- Training sets: EN only, NL only, **EN+NL joint**. Key cells: joint XLM-R-adapted vs MacBERTh on English, vs
  GysBERT on Dutch.
- Scripts in `scripts/tagger_*.py`, models on scratch (`tagger_models`), results `docs/evidence/one_tagger/`.

### 4. Reconcile with the cascade: one yardstick each way
- **Tagger → cascade records**: `scripts/bio_to_cascade.py`, reverse of the `gold_bio_export` mapping, reusing
  `_collect_step_c` / `_build_step_c` from `inception_tsv.py` (fixed to keep multi-token spans): FOOD_LU on the
  target → Step A; frame-layer LU → Step B (nearest LU to the target; adapter's priority rule as tie-break);
  role spans → Step C. Tagger runs per sentence over the gold `context_text`, the target's sentence decides.
  Score with `run_eval` on the 1,674 gold eval inputs, next to the qwen predictions of the weekend run.
- **Cascade → BIO**: run the cascade (qwen, `trifecta-batch`) on the BIO test sentences, anchored on each gold
  FOOD_LU token; convert with the `gold_bio_export` mapping; span-F1 on the same folds as the tagger.
- **English corpus into the cascade**: cascade on a stratified sample of the 77 English works (by genre),
  compared with the MacBERTh labels on the same sentences; tagger on a Dutch corpus sample vs the cascade's
  existing annotations. Agreement per frame, both directions.
- Always: by language, by frequency band, empty vs positive spans separately, anchorable subset vs full; no
  direct comparison of English token-F1 with Dutch Step B accuracy (different units).

### 5. Compare in one report
`docs/evidence/one_tagger/report.html` (local, self-contained): baseline reproduction; data per layer; MLM
before/after; the bases × training-sets table per language; both yardsticks; cost per 1,000 sentences (tagger
vs 5.28 LLM calls/row); where each approach fails (header-governed recipes, CURE afflictions, INGESTION).

### 6. Does the tagger generalise beyond its patterns? (Rik's caution)
Hiding test as in LONG_TAIL step 1: entries hidden from the training data (all their spans removed from train
sentences), then FOOD_LU recall on test sentences containing them, per frequency band; compared with the
cascade's 59–72% ingredient-question recall on the same hidden entries.

## Critical files
- Reuse: `trifecta_annotation/adapters/inception_tsv.py` (`parse_webanno_tsv`, `_collect_step_c`, `_build_step_c`),
  `adapters/gold_bio_export.py` (label mapping), `eval.py` (`run_eval`), `scripts/run_progress.py`,
  `scripts/gold_reeval_report.py` (language + frequency bands), `extracting-food-uses/multitask_setting/machamp_cv/*`.
- New: `adapters/inception_bio.py`, `scripts/{inception_to_bio,dapt_corpus,dapt_xlmr,tagger_train,tagger_eval,
  bio_to_cascade,cascade_to_bio,compare_approaches}.py`, `plans/steps/ONE_TAGGER.md`, manifest entries.

## Verification
- Step 0 reproduces 0.78 ± 0.02 before anything else.
- Unit tests: INCEpTION → BIO on a fixture (multi-token, nested, multi-line, INGR → Food_Material); round trip
  gold → BIO → cascade records → `run_eval` gives ~1.0 on anchorable rows.
- DAPT: held-out MLM loss drops for both languages; tagger fine-tuning on a 50-sentence dry run before full CV.
- Converters tested on copies, never on live gold.

## Gates (Rik)
After step 1 (data counts, IAA), after step 2 (MLM check, before any Lyceum use), before step 5's write-up.

## Step 0 result (5 Dec; `scripts/tagger_cv.py` → scratch `one_tagger/cv5_en/<run>/cv_summary.tsv`)

Own trainer (not MaChAmp, which needs CUDA) on the paper's folds, scored with the paper's `evaluate_cv`. Pooled F1:

| | MacBERTh | mBERT | XLM-R base | XLM-R large | paper MacBERTh | paper mBERT |
|---|---|---|---|---|---|---|
| all, micro | 0.765 | 0.767 | 0.781 | **0.804** | 0.782 | 0.748 |
| all, macro | 0.683 | 0.680 | 0.694 | **0.729** | 0.669 | 0.620 |
| FOOD_LU | 0.895 | 0.891 | 0.896 | **0.909** | 0.897 | 0.886 |
| COOKING_CREATION | 0.698 | 0.699 | 0.729 | **0.740** | 0.715 | 0.670 |
| PRESERVING | 0.779 | 0.756 | 0.754 | **0.804** | 0.761 | 0.728 |
| CURE | 0.730 | 0.731 | 0.752 | **0.782** | 0.768 | 0.730 |

- **Gate passed**: MacBERTh 0.765 against 0.782 (within ± 0.02). The gap is precision (0.750 vs 0.769), mostly CURE:
  our per-token argmax can emit orphan I- tags that the paper's reader counts as spans; MaChAmp decodes BIO-valid.
  Candidate fix: BIO-constrained decoding (after the queue, so the bases stay comparable).
- **The paper's MacBERTh advantage over mBERT disappears with our trainer** (0.765 vs 0.767); **XLM-R base is best**
  (5 of 6 frame groups); **XLM-R large best of all, 0.804, above the paper's MacBERTh on every frame group**
  (about 40 min per fold against 8 for base: 3 h 20 min for 5 folds). A multilingual base costs nothing on English: supports the one-model plan. Single seed;
  fold spread ~0.011, so confirm with 2–3 seeds before writing it up.
- Two out-of-memory crashes, both fixed: (1) random batches padded to a 486-word sentence, MPS cache never released →
  length-grouped batches + memory release; (2) that gave every batch its own shape, and MPS caches a kernel per shape
  (~40 GB) → pad to multiples of 64.
- Large vs base: +0.023, consistent (large wins all 5 folds, by 0.016–0.033) but modest (Rik: "not a *really* big
  jump"), at 5× the compute. The whole spread of bases is 0.04, about as much as the trainer moved mBERT/MacBERTh
  against the paper. **Consequence: steps 2–3 on XLM-R base; large once at the end, if 2 points matter then.**
  The Dutch ceiling (human agreement 0.40) is a bigger question than the base.

## Step 1 result (5 Dec; `adapters/inception_bio.py`, `scripts/inception_to_bio.py` → scratch `bio_inception`)

**Converter check against the paper's gold.** The English export converted with the paper's scheme agrees with
`gold_final` where it annotates (precision 0.82–0.90), but `gold_final` is *not* made from this export: only 254 of
its 810 sentences occur in it, and gold has about twice the spans (best single annotator's recall 0.52). Folding INGR_* into
COOKING_CREATION_Food_Material lowers precision (0.82 → 0.77) with no recall gain: **the paper left INGR out**.
So INGR is not the English ingredient slot; mapping it there would teach a joint model opposite things per language.
Layout now: the paper's 6 columns + INGREDIENTS + INGESTION; a source that never annotated a column carries `-`
there, which the tagger masks (no loss, not scored).

**Dutch data**: 5 documents, 222 sentences, 10,014 tokens (English gold: 810 / 44k), 2–5 active annotators per
document (≥ 100 labels). The curation layer holds 316 labels: unusable.

| column | NL majority | NL union | NL agreement (F1) | EN agreement (F1) | EN extra (vote2) |
|---|---|---|---|---|---|
| FOOD_ENTITY | 611 | 1,102 | 0.58 | 0.71 | 716 |
| FOOD_ATTRIBUTES | 230 | 719 | 0.45 | 0.57 | 121 |
| DESCRIPTOR | 81 | 350 | 0.27 | 0.48 | 134 |
| COOKING_CREATION | 260 | 1,167 | 0.25 | 0.59 | 121 |
| PRESERVING | 46 | 144 | 0.19 | 0.63 | 187 |
| CURE | 316 | 582 | 0.38 | 0.56 | 42 |
| INGREDIENTS | 273 | 881 | 0.33 | 0.60 | 95 |
| INGESTION | 68 | 146 | 0.33 | 0.62 | 22 |
| all | 1,885 | 5,091 | **0.40** | **0.63** | 1,438 |

- **Dutch disagreement is 82% omission** (one annotator marks a span, the other marks nothing there); same span
  with another label 5%, same label with another boundary 12%. The low Dutch agreement measures how completely
  people annotated, not conflict. A majority vote therefore throws away right spans; the union (overlaps in a
  column resolved by votes, then length) keeps them: 5,091 spans against 1,885.
- Dropped (no column in the paper's scheme): FOOD_Descriptor (NL 250, EN 1,626), COOKING_CREATION_Cook (239),
  CONJ (167), PR_Agent (39).
- English extra data: 1,387 sentences from the export not in `gold_final` (288 left out). But annotators there
  were incomplete (best single annotator's recall 0.52 against gold), so as training data it teaches false O's.
- Under ~100 spans in the majority version: DESCRIPTOR, PRESERVING, INGESTION. In the union only PRESERVING (144) and
  INGESTION (146) stay thin.

**Gate questions (Rik):**
1. Dutch gold: union (recommended: disagreement is omission) or majority?
2. INGR: its own column (now), or fold into COOKING_CREATION_Food_Material for Dutch only?
3. English export as extra training data despite its gaps, or `gold_final` only (recommended for the first run)?
4. Dutch folds by document gives only 5 documents (one with 23 sentences): leave-one-document-out, or folds by
   sentence within document (more stable, some leakage of document style)?
5. Thin layers (PRESERVING, INGESTION): add silver from the cascade now, or first see what the joint model does?

### Gate decisions (Rik, 6 Dec)

1. Dutch gold = **union** (`bio_inception/nl/union.tsv`).
2. INGR = **own column** (INGREDIENTS).
3. English export = **bronze**: train only, lower loss weight, never in test; tested as gold_final vs gold_final + bronze
   on the paper's folds.
4. Dutch folds: neither by document (4 docs) nor by sentence. **Contiguous blocks** per document (5 blocks, a
   one-sentence gap between them) for development, plus an **outside test**: the Dutch rows of the cascade gold
   (other documents), tagger trained on all Dutch INCEpTION, scored through `run_eval` (yardstick 1).
   Why: by document leaves 4 folds of very unequal size (one score per document, noisy); by sentence leaks
   neighbouring sentences (same recipe, same style, same words) into test. Blocks keep every document in every fold
   and cut the leakage where it is largest, at the neighbours; the cascade gold is the only test on texts the tagger
   never saw. Recommended by Claude, agreed by Rik ("sensible").
   **The English gold has the same problem** (Rik's suspicion, checked 6 Dec): the 255 `gold_final` sentences found in
   the export come from 9 documents, 3 of which give 181 (a preserving text, the agreement sample, a remedy text);
   the other 555 are not in the export, so their documents are unknown. The paper's folds are by sentence, so the
   English 0.78 carries the neighbour leakage too: an optimistic figure, and comparable to a Dutch block split, not
   to a Dutch outside test.
5. Cascade silver: **as comparison only** (step 4, yardstick 2), not as training data for now.

Correction (6 Dec): "Example (1).txt" in the Dutch export is the annotators' English practice text; moved to the
English bronze. Dutch = 4 documents, 199 sentences, 9,531 tokens, union 4,869 spans (FOOD_ENTITY 1,030, PRESERVING
129, INGESTION 144). FOOD_Descriptor (dropped) sits on the same span as a DESCR_* label in 91% (NL) / 98% (EN) of
cases: the paper kept only DESCR_*; nothing lost. FOOD_Count / FOOD_Unit are kept (FOOD_ATTRIBUTES).

### Parallel texts (6 Dec)

English–Dutch translation pairs are listed in `TWO_SIDED_VOCAB.md` § Parallel texts. For this plan: Stedman (both
sides proofread on Gutenberg) as a test of the joint tagger's consistency across languages on aligned passages
(step 4); Buchan (English INCEpTION annotations exist; Dutch 1780 translation) for projecting English annotations
onto Dutch as silver, once the Dutch full text is found. Step 3 also gets an English-only → Dutch cell and a learning
curve (all English + 25/50/100% Dutch) to measure what each language contributes.

### Translate-train with DeepL (6 Dec; `scripts/deepl_bio_docx.py` → scratch `deepl_bio`)

Rik's idea ("an artificial translation, for instance by DeepL"), docx route (Rik translates in DeepL).
- **What was translated** (English → Dutch): all of `gold_final` (810 sentences, every fold, test folds included) and
  the English bronze (1,410 sentences of the Oct 2026 export not in `gold_final`, spans both annotators marked).
- **How**: each span a font colour unique within its sentence; overlapping spans in extra copies of the sentence;
  a grey `[S<id>-<copy>]` key per paragraph. Reading back: copy 1's Dutch is the text, other copies' spans carried
  over by word matching (DeepL words copies slightly differently), leading Dutch function words trimmed when the
  English span did not start with one (*van voedsel* → *voedsel*).
- **Result**: pilot 40 sentences 97% of spans kept; full set 2,219 sentences, **14,956 of 15,632 spans (96%)**,
  3,955 via word matching, 517 trims; 1 sentence lost. Output `deepl_bio/full_nl.bio.tsv` (layout of
  `bio_inception`; `-` in INGREDIENTS / INGESTION for `gold_final` rows).
- **Status: bronze.** Modern, machine-translated Dutch: training only, never test. Teaches the frames, not the
  historical spelling (that is step 2's job).
- **Leakage rule.** The Dutch version of a `gold_final` sentence carries the same labels as the English. A model
  scored on a paper fold must not train on the Dutch versions of that fold's **test** sentences (nor dev). In
  `full_key.json`, `source == "gold_final"` rows have `sid` 0–809 = the sentence index in `gold_final.tsv` = the
  index in the paper's `folds.json`, so the filter is direct. The English bronze has no such constraint for the
  English folds (no overlap with `gold_final` by construction).

### All data together (6 Dec; Rik: "put them all together"; `scripts/build_joint_bio.py` → scratch `one_tagger/data/`)

`joint.bio.tsv` (extended layout, `-` where a source never annotated a column) + `sentences.jsonl` line for line
(source, lang, tier, `gold_index` for en_gold and for nl_deepl translated from gold_final, `doc` for nl_gold) +
`summary.md`. 4,638 sentences:

| column | en_gold | en_bronze | nl_gold | nl_deepl |
|---|---|---|---|---|
| FOOD_ENTITY | 3,365 | 748 | 1,030 | 3,843 |
| FOOD_ATTRIBUTES | 1,392 | 125 | 685 | 1,443 |
| DESCRIPTOR | 1,615 | 148 | 309 | 1,596 |
| COOKING_CREATION | 2,092 | 125 | 1,149 | 2,148 |
| PRESERVING | 1,552 | 188 | 129 | 1,685 |
| CURE | 4,176 | 42 | 562 | 4,121 |
| INGREDIENTS | – | 95 | 861 | 68 |
| INGESTION | – | 22 | 144 | 21 |
| sentences | 810 | 1,410 | 199 | 2,219 |

DeepL roughly doubles the Dutch for the paper's six columns; INGREDIENTS and INGESTION stay almost Dutch-gold-only.
Not yet in: projections from the Buchan and Cheyne alignments.

## Step 2: continued pretraining of XLM-R base (6 Dec, done)

Caveats discussed with Rik first (gain may be 1–3 points and hard to see on 199 Dutch sentences; Dutch ceiling may
be the annotation; tokenizer stays modern; language balance; OCR quality; mild leakage; compute). Rik: "go ahead,
exclude the cascade gold sources".

**Corpus** (`scripts/dapt_corpus.py` → scratch `dapt_corpus`):
- Excluded: every cascade-gold source: the 61 DBNL works (by id), the Dutch and English INCEpTION documents,
  preservare; English Gutenberg works by title keyword (17 hits, Miss Leslie wholesale, on the safe side).
- Paragraph filter: length, share of real words, word length, and **language** (own function words ≥ 12% and more
  than the other language's: the colonial OCR holds Latin appendices; *of* / *in* are Dutch and English).
- Held out: ~1% of each source's tokens as whole documents, at least one per source (Buchan's Dutch is held out:
  a fair test of 18th-century medicine).
- Dutch 25.8M train tokens: DBNL non-fiction / prose 13.2M (64 random works), Gutenberg NL 8.1M, colonial OCR 3.5M,
  Cheyne 0.2M. English 23.3M: event works 10.1M (56), cookery 8.2M (capped), medicine 5.0M (Gutenberg, authors born
  ≤ 1870; 400 books fetched, travel not reached: the event works hold 14 travel books).

**Training** (`scripts/dapt_xlmr.py` → scratch `one_tagger/dapt/xlmr_base/`): blocks of 256, languages 1:1,
47.3M tokens, 5,771 steps of 32, lr 5e-5, one epoch; output layer only at masked positions (a full 250k-word
logits tensor would be ~8 GB per batch); checkpoints every 500 steps; held-out loss every 1,000.
Speed test 1,535 tok/s → **≈ 8.6 h locally** (no Lyceum). Started Sun 6 Dec 11:16.
**Held-out MLM loss before: Dutch 2.89, English 2.00.** Check: both must drop.

**Result (finished 19:00, 7 h 45 min).** Held-out MLM loss (fixed masks, texts never trained on); e^loss = how many
equally likely options per hidden word piece:

| step | Dutch | English |
|---|---|---|
| before | 2.887 (≈ 18) | 2.004 (≈ 7.4) |
| 1,000 | 2.496 | 1.991 |
| 2,000 | 2.385 | 1.948 |
| 3,000 | 2.324 | 1.927 |
| 4,000 | 2.261 | 1.903 |
| 5,000 | 2.236 | 1.882 |
| 5,771 (end) | **2.228 (≈ 9.3)** | **1.874 (≈ 6.5)** |

Both dropped: Dutch by 0.66 (options halved), English by 0.13 (no forgetting of English; a small gain). The curve
flattens after step 4,000: a second epoch would add little. Incident: at step 2,000 the run slowed to a third
(553 tok/s, swap nearly full); killed and resumed from the step-2,000 checkpoint at 14:25, speed back (up to
~1,980 tok/s). Model: scratch `one_tagger/dapt/xlmr_base/final` (`--model dapt:xlmr_base` in the tagger scripts).

## Step 3: the tagger on the adapted model (6–7 Dec, first five cells done)

`scripts/tagger_joint.py`: any mix of the four sources, scored on both languages per fold: English = the paper's
folds (also through the paper's own recompose + evaluate_cv), Dutch = 5 contiguous blocks per document, one-sentence
gap; bronze training only at loss weight 0.5 (`tagger.py` now takes a weight per sentence); leakage rule applied
(nl_deepl rows from fold k's English test/dev left out: 231 in fold 1). Layers: the paper's seven + INGREDIENTS +
INGESTION; other nested levels dropped (rare, mostly DeepL). Dry run on CPU: both scorers agree.
`scripts/tagger_step3_queue.py` (log `logs/tagger_step3.log`) waits for the adapted model, then runs, cheap first:
adapted EN-only (vs step 0's plain 0.781), adapted NL-only, plain NL-only, adapted joint, plain joint (~5 h each).

**Result, first five cells (finished Mon 7 Dec 05:39).** Micro-F1, mean over 5 folds (± std). English = the paper's
scorer on the paper's folds; Dutch = our layered scorer on the block folds (41 test sentences per fold: noisy).

| model | trained on | English | Dutch |
|---|---|---|---|
| plain XLM-R base (step 0) | EN gold | 0.781 ± 0.009 | – |
| adapted | EN gold | 0.784 ± 0.004 | 0.473 ± 0.018 (zero-shot) |
| plain | NL gold | 0.342 (zero-shot) | 0.609 ± 0.029 |
| adapted | NL gold | 0.378 (zero-shot) | 0.614 ± 0.034 |
| plain | joint (EN gold + bronze, NL gold + DeepL) | 0.752 ± 0.020 | 0.619 ± 0.044 |
| adapted | joint | 0.758 ± 0.007 | 0.619 ± 0.041 |

- **Adaptation buys little in-language** (+0.3 English, +0.5 Dutch: inside the noise) and more **across
  languages** (Dutch-trained, scored on English: 0.34 → 0.38, beyond the ±0.01 spread). The held-out loss drop did
  not turn into tagging gains of the same size.
- **Joint training costs English 2.5 points**, all in recall (0.81 → 0.75; precision unchanged). Suspect: the
  English bronze (different annotators' habits, fewer spans). Untested: needs the gold-only ablation (gate 3).
- **Joint training helps the rare Dutch frames** (adapted, NL-only → joint): PRESERVING 0.03 → 0.22, CURE 0.36 → 0.49,
  INGESTION 0.08 → 0.34; costs COOKING_CREATION 0.54 → 0.50. Overall Dutch flat (0.61 → 0.62).
- An English-only model already gets 0.47 on Dutch zero-shot; FOOD_ENTITY transfers almost fully (0.80 vs 0.81).

Next cells: joint without en_bronze (running 7 Dec, fold 4/5); EN gold + NL gold only (no translations); then the
outside test on the cascade gold (step 4, yardstick 1) with `--final`.

### Step 3b: English-bronze ablation (7 Dec, in progress)

`xlmr_dapt__joint_nobronze_en` — sources `en_gold`, `nl_gold`, `nl_deepl` only (`scripts/tagger_joint.py`). Folds
1–3 (of 5): English exact micro-F1 **0.785 / 0.785 / 0.780** vs full joint **0.758** — dropping the English bronze
recovers most of the English-only score; Dutch block folds **0.61 / 0.58 / 0.64** (flat vs joint **0.619**). If fold
4–5 match, the −2.5 pt English joint penalty is the bronze false-O teaching, not Dutch.

**Parallel DeepL (pending re-tag):** `pairs.jsonl` has DeepL for all 798 pairs; `tags.json` was built before import.
After the GPU is free: `taaleigen.py tag --model …/xlmr_dapt__joint_final` then `compare`.

**Step 4 script:** `scripts/bio_to_cascade.py` — tagger on `gold_eval_inputs` → JSONL → `run_eval` (`--eval`).
Default model: scratch `one_tagger/models/joint/xlmr_dapt__joint_final`.

### Rare Dutch frames and Dutch idiom (taaleigen) (7 Dec; Rik: "up to what point the rare frame reflects dutch taaleigen"; `scripts/taaleigen.py`)

**1. Spelling vs vocabulary/idiom** (`taaleigen.py spelling` → scratch `one_tagger/taaleigen/spelling.md`). Gold spans of
the rare frames split by whether all their words occur in the DeepL Dutch as is, only after spelling modernisation
(rules: y→ij, ae→aa, dt→d, -sch→-s, gt→cht, open-syllable double vowels, z-→s-, c→k, …), or not at all. Recall,
adapted model, Dutch gold only → all four sources:

| frame | in DeepL | spelling only | vocabulary/idiom |
|---|---|---|---|
| PRESERVING | 0.00 → 0.16 (50) | 0.07 → 0.15 (27) | 0.00 → 0.12 (52) |
| CURE | 0.44 → 0.53 (302) | 0.24 → 0.36 (42) | 0.23 → **0.44** (218) |
| INGESTION | 0.06 → 0.23 (82) | 0.00 → 0.12 (16) | 0.02 → 0.09 (46) |

- Spelling explains little (85 of 835 spans); the residual is the bigger class.
- CURE: the translations help most where the words are *not* in them (structure transfers: who is treated, with what,
  against what). PRESERVING and INGESTION stay largely unsolved in every class.
- The residual is three things: archaic grammar the rules do not reach (*latet rusten*, *doetse in*, *roertse*,
  *hangen 't in*, *goet ende sterck*: clitics, *ende*), period materia medica (*Cubeben*, *Macis*, *Spicanardi*,
  *Bevergeil*), and idiom proper (*kregen* / *geschonken* for eating/drinking, *rijsttafelen*, *De Loop*). Only the last
  two are taaleigen in the strict sense; the first is period grammar.

**2. Parallel texts** (`taaleigen.py select | read-deepl | tag | compare` → scratch `one_tagger/taaleigen/parallel/`):
798 aligned pairs (score ≥ 0.7; English side has a cooking/preserving/cure span by the MacBERTh tagger): Stedman 363,
Buchan 196, Cheyne 239. Each pair tagged four ways by one adapted joint model (trained on everything, `--final`):
English; the 18th-c. Dutch; the same with modernised spelling; DeepL's modern Dutch of the English (Rik translates
`pairs_en.docx`, 226k characters). Per frame: of the pairs whose English has it, the share whose Dutch version has it.
Historical vs modernised = spelling; modernised vs DeepL = vocabulary + idiom, confounded with the 18th-c.
translator's freedom (shown per alignment-score band).

### Exact vs lenient counting (7 Dec; Rik: "maak ook een milde telling met gedeeltelijke overlap"; `scripts/tagger_lenient.py`)

Pooled over 5 folds, F1. exact = same words + same label (the paper's convention, all numbers above); overlap = same
label, a word in common; overlap, frame = a word in common, any label of the same layer.

| model, trained on | English exact / overlap / frame | Dutch exact / overlap / frame |
|---|---|---|
| adapted, EN gold | 0.78 / 0.86 / 0.88 | 0.47 / 0.55 / 0.59 (zero-shot) |
| adapted, NL gold | 0.38 / 0.46 / 0.52 (zero-shot) | 0.61 / 0.70 / 0.78 |
| adapted, joint | 0.75 / 0.83 / 0.85 | 0.62 / 0.70 / 0.75 |

- Boundaries cost ~8 points everywhere; with the role label freed as well, Dutch gains another 5–8 (it finds the frame,
  names the role wrongly more often than English does).
- Rare frames barely move (adapted joint, Dutch: PRESERVING 0.20 / 0.24 / 0.26, INGESTION 0.26 / 0.29 / 0.29):
  there the errors are real misses, not boundary or role quibbles. CURE does move (0.49 / 0.63 / 0.72).

**Parallel result, without the DeepL version yet (7 Dec 10:41).** One adapted joint model (`--final`, all data) on
798 pairs. Of the pairs whose English has the frame, share whose Dutch version has it too (18th-c. Dutch /
modernised spelling): FOOD_ENTITY 0.85 / 0.83, COOKING_CREATION 0.64 / 0.62, **PRESERVING 0.34 / 0.34**, CURE 0.93 /
0.91, INGESTION 0.54 / 0.49. Closest pairs (score ≥ 0.80) alike (PRESERVING 0.39).
- Modernising spelling does not help (slightly hurts): the adapted model reads old spelling; spelling is not the issue.
- CURE carries over almost fully; PRESERVING is lost in two thirds of pairs. A look at those (score ≥ 0.75) shows
  three causes mixed: the English tagger's own false alarms (*dried* shirt, *dried* forest: not food preserving); the
  translator dropping or changing content (*preserved hogs* → *levende Varkens* 'live pigs'; *fermented liquors* →
  *zwaar bier en andere sterke dranken* 'heavy beer and other strong drinks'); and real Dutch misses
  (*ingelegde Gember* 'preserved ginger', *uitgegist* 'fermented').
- The DeepL version (Rik translates `pairs_en.docx`) separates the tagger's general Dutch weakness from period
  idiom: if DeepL's modern Dutch also keeps PRESERVING in only ~⅓ of pairs, it is the tagger; if it keeps far more,
  it is the 18th-c. language.

#### DeepL condition (7 Dec, Rik's translation of `pairs_en.docx`, stored as `parallel/pairs_nl_deepl.docx`)

Carried-over share, 18th-c. / modernised / DeepL: PRESERVING 0.34 / 0.34 / 0.43, INGESTION 0.54 / 0.49 / 0.67,
CURE 0.93 / 0.91 / 0.71, FOOD_ENTITY 0.85 / 0.83 / 0.81. Per book PRESERVING DeepL: Stedman 0.62, Buchan 0.21,
Cheyne 0.33.
- Reading: period idiom and translator freedom explain part of the preserving/ingestion loss (DeepL: *ingemaakte
  groenten*, *gefermenteerd*, *gegeten*), but literal modern Dutch still keeps preserving in < 50% of pairs, and no
  better for Buchan/Cheyne: the tagger is also weak on Dutch preserving as such (thin Dutch training data).
- CURE drops with DeepL: in the 18th-c. Stedman Dutch the tagger fires CURE on officers' names/titles in sick lists
  (89 hist-only pairs), a register habit shared with the English tagger; the 0.93 overstates.
- Next: more Dutch PRESERVING training data (Preservare examples, see memory) is the lever, not spelling.

#### Preservare as Dutch PRESERVING silver: titles only (7 Dec)

`scripts/preservare_silver.py` → scratch `one_tagger/data_silver/preservare.*`; source `nl_preservare` in
`tagger_joint.py` (weight 0.5, only the PRESERVING layer annotated, other layers `-`).
- Preservare labels practices **per recipe**: 1,380 of 3,332 recipes carry a preserving signal (85 by a human
  practice tag, the rest by preservare's technique labels). Only **92 titles** hold a preserving verb, and the first
  all-sentence version found 381 sentences, ~180 of them *droogen* as a plain cooking step.
- Rik (7 Dec): this is multi-level content. The title governs ("Abricosen hoe men die Confyten zal"), the body
  instantiates ("kookt ze in suiker"), without the verb. A sentence tagger cannot see the title, so body steps are
  left out rather than given an inherited label (that would teach it preserving in plain cooking steps). Only titles,
  read by their fixed patterns (`X , hoe men die V zal`, `GEDROOGDE X`, `V van X en Y`). Rules only; a
  tagger-filled version would leak Dutch gold into CV.
- **The title is the judge, not preservare's automatic labels:** a preserving verb in the title is preserving by the
  human practice tags in 57/59 (the 2 others borderline); recall 57/85. A sample of 15 "salting"-only recipes held
  1–2 preserving ones (salt as an ingredient). So no pre-filter on those labels: all 3,332 titles → 115 with a
  preserving verb → **98 read by pattern, 110 PR_LU, 111 PR_Food_Patient**.
- **Rik's claim: gold truth is limited in its reach.** Sentence-level gold can only record frames that are evoked
  locally. Here the recipe-level evidence (1,380 recipes) against what a sentence unit can hold (92 titles) shows
  how much falls outside it, and every score on that gold inherits the same horizon. But most of the 1,380 are
  automatic technique labels (salting 962, noisy: *zout* as an ingredient), so 92/1,380 is mostly noise. **Clean
  count, on the 85 human-labelled preserving recipes:** verb in the title 57, in the body 34, **nowhere 15 (18%)**;
  the body lacks the verb in 51/85. So 18% of recipes are preserving without any local cue, and most body steps
  are preserving only by position: both out of reach for sentence-level gold.
- Run queued: `xlmr_dapt__joint_preservare` = the adapted joint run + `nl_preservare` (log
  `logs/tagger_preservare.log`). Compare Dutch PRESERVING with `xlmr_dapt__joint` (exact 0.20).
- Later: a two-level tagger (title + sentence as input, inherited-vs-stated flag on the label, scored per recipe);
  first check how the Dutch gold annotators labelled body steps under a preserving title.
