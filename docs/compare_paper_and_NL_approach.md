The draft and your work share the same scientific story; the fit is **Dutch staged A→B→C + stage-wise eval** as the counterpart to the English track’s **all-at-once** protocol (they **departed from IOB** annotations rather than staying in stacked token tagging).

**Dutch methods snapshot** (procedure diagrams, frozen eval tables, regime × frame contradictions): [PAPER_REPORT.md](PAPER_REPORT.md).

## What the draft already claims

1. Food’s **non-nutritional uses** (CURE, PRESERVING) are the hard long-tail problem
2. **LLM silver → human gold** with correction rates by frame
3. CURE/PRESERVING need more correction than FOOD/COOKING
4. Then fine-tune sequence labelers for scale

Your numbers already echo (3): Step B F1 CURE **0.52** vs COOKING **0.84** / PRESERVING **0.86**; Step C soft micro CURE **20.8** vs INGESTION **45.5**. The draft’s Table 2 is the English twin of that finding.

## Where you plug in (especially “comparing stages”)

The draft treats annotation as **one joint pass** (post-IOB). You have an explicit **cascade**. That is the natural ACL angle:


| Paper section        | Your material                                                                                    | Stage-comparison story                                                                                     |
| -------------------- | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------- |
| §3 Schema            | Same frames + roles (FOOD → COOKING / PRESERVING / CURE; you add **INGESTION**; paper has DESCR) | Same guideline family; Dutch as the Limitations “cross-lingual” case                                       |
| §4 LLM silver        | A→B→C with instructor/Pydantic; model compare (`compare_llm_models`)                             | Don’t only compare **models** — compare **stages**: A easy (91.7%), B mid (69%), C hard (30.3% soft micro) |
| §5 Harmonization     | Gold UIs + silver→gold correction                                                                | Correction rate **by stage and by frame** (not only by joint layer)                                        |
| §6 Fine-tune / scale | GijsBERT / GloBERTise Step B; Step C stays LLM; KWIC batch                                       | Staged specialization: classifier for B, LLM for C — vs one joint all-at-once model                        |
| Limitations          | Explicitly flags historical Dutch                                                                | You *are* that experiment                                                                                  |


**Comparing stages** = show that each stage asks a finer question (entity → scenario → roles), so scores fall as specificity rises:

- **A** filters ~1/3 of KWIC noise (dropout 32.7%) → cheap precision for "is this food?"  
- **B** gets macro-frame mostly right except long-tail CURE/INGESTION/NONE  
- **C** is where silver→gold pain lives (qualia boundaries, missing afflictions, etc.)

That reframes the paper’s headline (“LLMs struggle on CURE/PRESERVING”) as: **entity/frame detection is mostly solvable; use/role extraction is not** — which justifies both staging and fine-tuning.

## Concrete ACL packaging

1. **Shared claim** — Alternative food uses in historical text; CURE/PRESERVING hardest.
2. **Your contribution block** — Dutch KWIC corpus + **staged** silver pipeline + stage-wise gold metrics (308 gold / 93 with Step C).
3. **Table to add next to paper Table 1–2** — per-stage P/R/F1 (or accuracy) + correction rate by frame × stage.
4. **Optional contrast** — single-prompt BIO (paper) vs staged A→B→C (you): same guideline layers, different annotation protocol cost/error profile.
5. **Don’t force-fit yet** — MaChAmp Table 3 / lexicon baseline is their English track; your GijsBERT is the Dutch Step B analogue, not a full §6 replacement unless you train BIO on Dutch gold.



## Honest mismatch (keep as scope, not friction)

- **Language:** paper EN; you NL (good Limitations fill-in).  
- **Representation:** token BIO vs structured frame/qualia JSON.  
- **INGESTION** is yours; paper’s DESCR/FOOD_ATTRIBUTES are thinner in your pipeline (Step A formal layer only).  
- Paper still has empty LLM/F1 tables — your frozen eval can populate a **Dutch** column or a parallel “staged pipeline” subsection without waiting for their EN numbers.

## Frame parsing targets the wrong unit

Both tracks assume **one sentence = one frame-evocation site**: a lexical unit inside the line, and every frame element as a token span in that same line. Recipe and remedy books are organized by **entry**, not by sentence. The head names the dish, preparation, or affliction; the sentences underneath list participants and procedure. Frame semantics has no standard slot for “the frame was evoked one level up.”

That unit mismatch is **orthogonal** to the **water** problem (below). CURE/product-only-in-the-head fails even when every noun in the sentence is tagged correctly.

### Why English gold understates the unit problem

`gold_final.tsv` is **810 pre-cut sentences**, not chapters or entries.

| Signal | English gold (`gold_final.tsv`) |
|--------|----------------------------------|
| CURE sentences with an affliction span in the same sentence | **342/368** (~93%); only 26 without |

Rare two-sentence splits (e.g. header “good for headaches” + body “Steep in good vinegar…”) exist but gold selection mostly kept lines that still state the affliction. **Sentence-level F1 therefore cannot surface the failure mode** (affliction or product only in the entry head).

### Annotating only “good” examples does not help

The same optimism comes from **what gets labelled at all**, not only from sentence vs entry.

| Pattern | Effect |
|--------|--------|
| English `gold_final.tsv` | LLM pre-label + human fix on lines that already look annotatable; correction rate measures polish on silver, not discovery of hard genre |
| IAA-agreed exports (EN and NL) | Rows where annotators converged quickly — easier, more complete spans (`inception_nl_v2_iaa_agreed_gold.csv`; EN merge batch — see [DECISIONS.md](DECISIONS.md) 14–15 Oct 2026) |
| Skipped / omitted cases | WebAnno-style work can leave hard windows blank; empties read as negatives in training but were never judged |
| Short windows | True negatives are trivial when the snippet never contained a frame element anyway |

**Annotating more of the same easy slice raises F1 without changing what the system fails on** (head-only goals, chapter CURE, homograph *water*, prep vs remedy in one book). That is the same trap family as header inheritance inflating per-row accuracy ([DECISIONS.md](DECISIONS.md)).

**What actually helps:** quota by **regime × phenomenon** (COOKING↔CURE, head-only product, dose vs eat), deliberate **hard negatives**, adjudication on **disagreement** — not expanding gold with another batch of convergent “good” sentences. Dutch policy is already stated in [ANNOTATION_STRATEGY.md](ANNOTATION_STRATEGY.md) (no disagreement-driven auto-growth; cap per lemma).

Dutch measurement on uncut structured material ([PLAN.md](../PLAN.md) section 9e) shows the entry mechanism: **71%** of `voc_recipes` name the goal only in the title whose head never appears in the body; English recipe books score **45.9%** on the same head-token test — a title-style gap (opaque Dutch dish names vs compositional English heads like `CUCUMBER SOOP`), not evidence that sentence parsing is sound in English. `MEDICAL` text segments at **5.5%** because the organizing axis differs (formulary = preparation name; remedy chapter = affliction in the head). **Header inheritance is not a free win:** scoring one stated affliction across 40 remedy lines inflates accuracy and scope ([DECISIONS.md](DECISIONS.md), 16 Oct 2026). Dutch production keeps `structural_goal` off the trust path for that reason.

### Separate problem: polysemous media lemmas (e.g. water)

Eyeballing “too much water” in English output is usually **not** the entry-level flaw. It mixes three distinct issues:

1. **Schema / Step A scope (often intentional in EN gold)** — The English guidelines and Stage 1 prompt treat many **cooking media** as `FOOD_LU` (`"boiling water"` is a positive example in `extracting-food-uses/prompts/english/stage1_food_entity.py`). In a recipe sentence, that can be **correct** under “extended food” while still wrong for analytics that want **dish/product** mentions only. Dutch Step C separates medium as `PR_Medium` / process ingredients; English BIO collapses entity and medium into one layer.
2. **Gold / corpus selection bias** — `gold_final.tsv` is recipe-heavy and concentrates kitchen media (~27% of B-FOOD are water, sugar, salt, vinegar, wine, milk, butter, oil, honey, syrup, broth, flour; `water` is the single most frequent food head). Models trained or evaluated on that slice **over-predict** those lemmas even where context is not culinary.
3. **True false positives (homograph / non-practice)** — Flood, river, urine (“troubled water”), grammar examples, tree-watering, etc. Dutch KWIC batches hit the same spiral via lemma-driven harvest ([ANNOTATION_STRATEGY.md](ANNOTATION_STRATEGY.md): cap per lemma, polysemous *water* / *boter*). Fix path: **context gate + sampling**, not entry segmentation.

Comparing tracks: hold media lemmas out of pooled Step A / `FOOD_LU` F1, or report per-lemma precision; do **not** treat water errors as evidence for or against chapter-header parsing.

### What to do on the unit problem (conceptual, not a retag pass)

- **Unit = entry**, not sentence — head evokes frame + structurally given element; body lines state participants and procedure without re-deciding the frame.
- **Inherited vs stated** on any propagated field; **score once per entry**, not per sentence.
- **Food gate** and **literary/travel mention-based** scope stay as in section 9e — no entry-level goal there.

Entry-level reframing does not replace lemma caps, denylists, or a clearer EN/Dutch rule for “is this token in scope as a food **entity** vs cooking **medium**?”

### How to compare EN and NL fairly

Do **not** line up English token F1 with Dutch Step B accuracy — different cuts, and English gold is biased toward sentences that still contain the frame element.

Use **one cross-track probe**: *where does the governing frame element live?* (head only / body only / both). Section 9e’s goal-reachability figures are the recipe-side version (Dutch 71% head-only vs English recipe books 45.9%).

**Three reporting rules:**

1. **Element location, not pooled F1** — same head/body/both definition on both languages.
2. **CURE** — do not use `gold_final.tsv` alone; it has already dropped most head-only afflictions. Test on full chapters (both languages) or treat English CURE structure as **untested** on that axis. Dutch stored gold is also weak here (food-centered `context_text`, median ~367 chars; 10/82 CURE rows rejoin to source chapter).
3. **Food / Step A (water axis only)** — report with kitchen-media lemmas held out, or macro-F1 per lemma; Dutch labelling caps lemmas per batch for this reason ([ANNOTATION_STRATEGY.md](ANNOTATION_STRATEGY.md)). English gold has no cap and encodes media-as-`FOOD_LU` by guideline — keep this metric separate from rules 1–2.
4. **Gold growth** — do not treat IAA-agreed or “clean” sentence batches as comparable difficulty to `cort_voc_db` / full-chapter probes; report **where** new labels were sourced (easy vs hard stratum), or comparison is misleading.

**Bottom line:** Fit as *the staged, cross-lingual operationalization of the same schema*, with **stage comparison** as the main empirical contribution: show that the paper’s hard frames are hard *because Step C (uses/roles) fails*, not because food mention detection fails. That turns A→B→C from engineering into the result — and the **annotation unit** (sentence vs entry) must be named in Limitations whenever EN and NL metrics are juxtaposed.