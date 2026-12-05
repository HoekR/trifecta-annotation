# Long tail: the word is scarce, its context is not (3–4 Dec 2026)

## Idea (Rik)

- A long-tail item is rare along one dimension (how often its word occurs), but **the context it appears in is not
  scarce**: the same kinds of context recur with many frequent words. Those contexts, learned from the frequent
  head, can detect new long-tail words. Scarcity is only scarce from one point of view.
- **The context has to be regularised first.** Literal contexts do not recur (the trifecta cascade and the
  resolutions in `~/develop/formulation` both show this). Formulation's skeletons are for very formulaic text;
  recipe and narrative contexts vary more. **Frames are the regulariser**: different wordings, one situation, with a
  food role.
- **Discovery and check use different dimensions.** Deputies (the example that started this): context discovers,
  attendance lists check separately. Food: the frame discovers, the thesaurus checks.
- Not specific to deputies or food: any long tail where the items are rare but their situations are not.
- Rests on known methods (positive-unlabelled learning, slot bootstrapping); it is a framing, not a new algorithm.

## Known limits

- When the context is also thin (extremely rare words), the detector favours tail words that look like the head.
- Frame matching is only partly suitable **in our setup** (Rik, 3 Dec): the pipeline is anchored on known food
  words, and our role schema is cut for the dish, not for what goes into it (below). Not a limit of frames in general.

## Pre-check (3 Dec, read-only, routed run, 17,617 rows)

Step C puts the target word in the food role 42% of the time for words with < 10 occurrences, ~24% for > 10k: rare
words are **not** normalised away. But about half of food roles are empty, 42–63% of fillers are verbatim in the
passage, and every row was anchored on the food word.

## Step 1: hide thesaurus entries, see if the frame finds them

- **Corpus:** recipe/household works: KB, LDK, Google Books and Wannee cookbooks (`sources()` in
  `scripts/run_indies_harvest.py`) and the DBNL recipe works (`_WORK_REGIME`, without *Nederlands
  displegtigheden*). 22 works, 17.2M characters.
- **Hidden:** 60 thesaurus entries, 15 per frequency band (occurrences in these works: < 10, 10–99, 100–999,
  ≥ 1000), seed 20261203. Whole entries: preferred term and every alternative label (189 labels).
- **Passages:** anchored on the frame-evoking verb (reviewed verb lexicon; ambiguous / no-frame verbs skipped)
  within 180 characters of a hidden word, up to 5 per entry: 259 passages, every entry reached. Plus 259 control
  passages with the same verbs and no hidden word.
- **Annotation:** verb-first pipeline (`trifecta_annotation/pipeline_verb.py`: Step A is a lexicon check, Step B
  with verb hint, Step C unchanged), local Ollama (qwen2.5-coder).
- **Dry run finding (4 Dec):** COOKING_CREATION has **no ingredient role**: Method, Process, Food_Product (= the dish).
  In "gesneden aardappelen en uien … frikadellen" the frame rightly gives *frikadellen*; the onions have nowhere to
  go. 3 of 20 hidden words landed in a food role. Frames themselves were plausible in 19 of 20.
- **Decision (Rik, 4 Dec):** add a **test-only ingredient role**: after the frame, ask which foods the verb's action
  handles, copied as written. Production Step C unchanged. Dry run: hidden word found in 15 of 20, but the model
  lists every food in the passage (not only the verb's), with noise (*dragma*, an author's name, an index of recipe
  titles). So this role is closer to food recognition than to the frame's slot; the controls measure the noise.
- Script `scripts/long_tail_food.py` (`select`, `annotate`, `report`); datasets `long_tail_step1_inputs`,
  `long_tail_step1_annotations`; report `docs/evidence/long_tail_food/step1.html`; candidates for reading
  `docs/evidence/long_tail_food/candidates.xlsx`.

### Result

Full run 4 Dec 2026: 498 passages (some selected passages had no verb hit after windowing), local Ollama, 9 s/row.
Report `docs/evidence/long_tail_food/step1.html`.

| band | entries | passages | frame given | hidden word in frame's food role | in ingredient answer | entries found at least once |
|---|---|---|---|---|---|---|
| < 10 | 15 | 36 | 97% | 6% | 72% | 80% |
| 10–99 | 15 | 73 | 99% | 10% | 59% | 100% |
| 100–999 | 15 | 75 | 93% | 11% | 69% | 100% |
| ≥ 1000 | 15 | 74 | 100% | 15% | 68% | 93% |

- **The frame's own food role does not find hidden words** (6–15%), and it does worse for rarer words. Our roles
  name the dish; confirmed at scale, not only in the dry run.
- **The ingredient question finds them about equally across bands** (59–72%; the rarest band is not worse). So no
  selection bias against rare words at this stage.
- **But it is food recognition, not frame specificity.** Controls: 974 fillers in 259 passages (~3.8 per passage),
  97% copied from the passage, 65% outside the vocabulary. The test does not check that the verb handles the word.
- **The controls turned into discovery.** The thesaurus (1,864 labels) lacks common recipe words: *sago, vanille,
  krenten, framboos, stroop, sinaasappel, kwartel, rijstmeel, gehakt*. Eye count of 80 unique candidates (rough):
  ~45% food missing from the thesaurus, ~25% materia medica and other substances (household books include
  remedies: *vitriool, hoenderdrek, diptam*), ~12% vessels and tools, ~15% fragments. Some "missing" are only
  inflections (*asperges* vs *asperge*). 579 unique candidates in `candidates.xlsx` (`rik_food` column).
- So the hidden-entry test underestimates the tail: the thesaurus is thinner than assumed.

### What the missing words cost (4 Dec, read-only count, same 22 works)

- About 30 clearly-food words missing from `Food_terms.csv` (stems with plurals) occur **~7,700 times** in the works
  (~4% on top of 199k thesaurus hits; a lower bound): *vanille* 1,649, *gehakt* 953, *krenten* 777, *stroop* 699,
  *sago* 547, *tomaten* 357+34, *frambozen* 335, *bitterkoekjes* 298, *sinaasappel(en)* 451, *zuring* 266,
  *karnemelk* 258, *haver* 178, *rijstmeel* 124. (*rozijnen*, *champignons*, *zuurkool* first counted, then found to
  be in the thesaurus; excluded.)
- **98% sit within 180 characters of a known food word.** For collecting passages the gain is almost nothing; for
  items it is total: the pipeline anchors on the thesaurus word, so *vanille* never becomes a row's target, and every
  per-food count or export reads zero.
- Some gaps are only word forms: the thesaurus has *kers*, *asperge*, *champignons*, the text *kersen*, *asperges*,
  *champignon*. Base-form matching fixes these without an LLM.
- **Van Erp's ingredient list** (newspaper recipes 1941–2000, 1,275 ingredients,
  `~/develop/Dutch-historical-recipe-trends/vegetables.csv` etc.) is **not loaded by the pipeline**. It has *krenten,
  kersen, tomaten, frambozen, bitterkoekjes, sinaasappel, karnemelk*; *vanille* and *stroop* only in compounds
  (*vanillesuiker*, *appelstroop*); not *gehakt, sago, zuring, rijstmeel, kwartels, asperges*. It would cover about
  35–40% of the count above. Modern spellings, no Indies terms (those are mostly pre-1950, Rik), auto-extracted with
  noise (*geraspte*, *zachte*; *champignons* matched to stem *ham* in `vlees.csv`): read before merging.

### The embedding route was lexicon-bound by design (checked 4 Dec)

- `plans/steps/EMBEDDING_CANDIDATES.md`: the pool was `food_snippets_long_kwic` (passages already found by the
  lexicon); retrieved spans needed a thesaurus alias to become rows; the rest (197 of ~700, 28%) went to
  `embedding_candidates_semantic_only`, never read. Adopted only as a re-ranker of KWIC hits (E5a); "hybrid
  discovery" deferred. So it could not have overcome the lexicon, and that does not mean embeddings cannot.

### Verbs (Rik, 4 Dec)

- Comparing the verb route and the food route in Step A/B was the right instinct but too literal: it compares
  words, while the link between verb and food is the situation (frame instance), often several clauses apart
  ("neem krenten … kook het").

## Structure (4 Dec, after Rik: "this feels more like incident chasing than a structured approach")

After step 1 each finding was turned straight into a fix (verb-only question, van Erp merge, the 197 discarded
embedding hits). That is incident chasing. Structured instead:

### Rik's observations (4 Dec)

- **The long tail is the problem, and coverage depends on the initial view.** The thesaurus was built from a
  starting point (how it was "trained") and has no structured way to find what lies outside it. That is why the
  (abstracted) context was proposed as a **finding aid**, not as an annotation step.
- **The Indies gap is structural:** it comes from missing cookbooks (chased by hand on the internet), not from
  missing words. More vocabulary cannot fix a source that is not in the corpus.
- **An annotation-based (IOB) approach has a different but comparable limit:** it is pattern-based and does not
  generalise beyond the patterns in its annotated examples. Its initial view is the training set.

### Three layers of coverage, each bounded by an initial view

| layer | question | bounded by | today's evidence |
|---|---|---|---|
| corpus | are the sources there? | which works were collected | Indies: missing cookbooks |
| vocabulary | can the pipeline name the item? | thesaurus (or IOB training set) | step 1; *vanille* 1,649 occurrences, zero rows |
| annotation | what is said about a passage? | frames, Steps A–C | frame role 6–15%: roles name the dish |

The long-tail question lives in the vocabulary layer. Frames were a tool there, not the subject. Each layer caps the
next; measure them separately, earliest first, on recall (cascade stage metrics).

### Plan

1. **Target (open, Rik).** Which deliverables need item-level completeness (per-food counts over time, the
   kg_mockup export, Indies names), for which periods and genres? This decides how much coverage is enough.
2. **One yardstick for the vocabulary layer:** the step 1 hiding test (hide known entries, recall per frequency
   band, noise from controls), split by period and genre. Every candidate source is measured on it, same works.
3. **Candidate sources, compared on that yardstick** (none built until 1 and 2 are settled):
   - context as a finding aid: situations abstracted from found instances, searched in raw text with no lexicon
     anchor (the main candidate, because it is the only one not bound to an existing word list);
   - baselines: word-form matching; van Erp's list; the LLM ingredient question (step 1); an IOB tagger if trained
     data exists.
4. **Corpus layer separately:** the Indies gap is a collection question (which cookbooks are missing), tracked in
   `plans/steps/INDIES_NAMES.md`, not solved by vocabulary.
5. **Then broaden:** other genres (but note: in administrative sources the object is the meal, not the food item, a separate track: `ADMIN_FOOD_POC.md`), structural slots (recipe titles), deputies as a second case.

## Consequences for the cascade (4 Dec, thinking, no code)

1. **The thesaurus is the real first stage and its recall was never measured.** Every recall figure (sieve
   keep-recall, verb vs noun route, gold agreement) is conditional on the thesaurus: recall among words it already
   knows. By the cascade rule (early stages on recall) we have measured from the second stage onwards.
2. **More words add rows, not passages.** 98% of missing-word occurrences sit within 180 characters of a known food
   word. Expansion mostly sends the same passage through the cascade again with another target; cost scales with
   rows (5.28 LLM calls each), so the extra calls buy items, not text.
   - Reading (Rik's question): **passage recall is probably already high; entity recall is what is limited.**
     Caveats: "within 180 characters" means within reach, not proven harvested (route filters, the Step A sieve and
     windowing decide that); measured only in the 22 recipe works and for ~30 fairly frequent missing words, not the
     truly rare; and the frame assigned to the passage belongs to the known word's situation, which is often but
     not always the tail word's.
3. **Step A meets words it was not trained on, and the tail is more ambiguous.** The sieve was trained and
   thresholded (0.98) on thesaurus targets; rare new words are out of its range. Tail words bring homographs
   (*gehakt* = "chopped", *haver* in names, *stroop*). Keep-recall must be measured on new words separately, or
   the sieve silently undoes the expansion.
4. **Step C barely changes.** The tail is visible through the target word, not through roles (roles name the dish).
   Fine for per-food counts; ingredients of a dish still are not in the frame.
5. **Evaluation is weighted toward the head.** The gold set was built from thesaurus targets, so frequent words
   dominate the metrics. Break every evaluation down by frequency band, as in step 1, or tail gains disappear in
   the averages.
6. **Results become versioned by the vocabulary.** A per-food count over time changes when the thesaurus grows:
   each row needs the vocabulary version it was harvested with. TEI re-harvests no longer resume-match old record
   IDs, so an expansion means harvesting only the new terms (a delta).
7. **Discovery stays outside the cascade.** Context as a finding aid feeds the thesaurus; it is not a new stage.
   Loop: discover → Rik's verdict → new vocabulary version → harvest the delta → cascade. The human check sits once
   per word, not per row.

**Open (Rik):**
- Unit for tail foods: one row per target, or the passage annotated once with several foods? (decides the cost in 2)
- ~~Version the vocabulary~~: dropped, see "thesaurus as normaliser" below.
- ~~Which cascade metrics to redo by frequency band~~: unanswerable as asked; depends on the research question
  (below).

## Rik's reply and what followed (4 Dec)

### Frames: enough at the situation level, not for the item

- Frames were meant as the abstraction (a model). Step 1: the situation was plausible in 93–100% of passages, also
  around the rarest words. What failed is the next step, finding the role filler: our schema has no role for what
  goes in (see the manuals below), and the test-only ingredient question bypassed the frame (food recognition).
- So a frame only finds what its roles have room for, and the role has to be filled through the situation.

### The thesaurus as normaliser, not gate

- Versioning the thesaurus (cascade consequence 6) does not fit the model idea (Rik): it treats the thesaurus as
  the definition of what exists. In the model idea a food is whatever fills the role in the situation; the
  thesaurus normalises fillers to concepts afterwards and serves as the check. An unknown filler is then
  unnormalised, not invisible.

### Three research questions that exclude each other (Rik: "different RQ scopes at stake")

| question | unit | needs | role of the thesaurus |
|---|---|---|---|
| How is food talked about? (frames) | situation | stable anchors, frame precision | anchor, fine as it is |
| Which foods are there, incl. the tail? | item | open vocabulary, discovery | check and normaliser, afterwards |
| How does food talk differ across sources/modes? (meals, `ADMIN_FOOD_POC.md`) | document, rate | the same instrument everywhere | fixed, whatever it is |

- Opening the vocabulary (question 2) breaks comparability across sources (question 3); head-weighted metrics are
  right for 1 and misleading for 2. The cascade was built for 1; the long tail is 2; meals are 3. Which metrics to
  redo follows from which question a track serves.

### Does a larger vocabulary broaden the harvest? (rerun 4 Dec, read-only)

Same ~30 missing words, known food word within 180 characters:

| works | words | thesaurus hits per M words | missing-word hits | no known food word nearby |
|---|---|---|---|---|
| recipe (22) | 3.1M | 65,000 | 7,728 (2,524/M) | 2% |
| DBNL travel (44) | 3.9M | 8,000 | 91 (24/M) | 30% |
| DBNL literature (150 sampled) | 7.0M | 7,000 | 128 (18/M) | 48% |

- Rik's expectation holds: food words cluster, so in recipe works the head carries the tail into the harvest.
  Outside them a missing word is often isolated, but in absolute terms that is ~90 mentions in 11M words.
- Caveats: the word list is cookbook-derived (the tail in travel accounts is likely other words, not counted);
  homographs inflate travel/literature (*haver* in names, *gehakt* = "chopped").
- Script: scratchpad `gain2.py` (not kept; rerun from this description if needed).

### Food frames are a heuristic bias too (Rik)

- Same structure as the thesaurus, one level up: the thesaurus fixes which things count as food, the four frames
  fix which situations count as food talk (cooking, preserving, curing, eating). Outside fell trade (commodity)
  and meals (INGESTION is the act, not the occasion).
- Each layer brings its own initial view: corpus (which sources), thesaurus (which things), frames (which
  situations). A discovery method can rest on at most one and should be checked on another.
- Measurable like the thesaurus: passages about food by an independent route that the cascade calls NONE, per
  mode; the administrative sources are the obvious first test.

### The ingredient relation is in the TRIFECTA schema; our pipeline dropped it (manuals, 4 Dec)

- `docs/Annotation_Guidelines_final.pdf` (v2.0, 10 Feb 2026):
  - a separate **Ingredients frame** ("food is COMPOSED BY/OF"): `INGR_Material_LU` (material) and
    `INGR_Food_Product` (what is made of it). An entity frame: no verb needed.
  - COOKING_CREATION has **`Food_Material`**, "the raw food to which a culinary process is applied" (from merging
    APPLY_HEAT); described in the text, missing from the guideline's own label list.
  - "For the COOKING_CREATION frame, we consider only the two core FEs, Cook and Produced_Food": a deliberate
    choice; FrameNet's frame has more elements (which ones: not checked, the FrameNet site did not respond).
  - Recipe-title rule: the whole title is `INGR_Food_Product` when the text below describes its preparation
    (matches the title finding in PLAN.md §9e).
- Our pipeline (`docs/LABEL_MAPPING_EN_NL.md`): COOKING_CREATION keeps only Food_Product, adds Method and Process;
  `Food_Material` and `Cook` only "also in WebAnno". **The Ingredients frame is mapped to INGESTION** (`INGR_*`
  under INGESTION; `INGESTION_Food_Patient` ↔ `INGR_Food_Product` / `INGR_Material_LU`). That looks like a mix-up
  of the prefixes INGR (ingredients) and INGESTION (eating).
- So step 1's "COOKING_CREATION has no ingredient role" is our adaptation, not frames and not TRIFECTA. The
  frames chosen (four event frames, verb-anchored) left out the one relation that is about composition and needs
  no verb, the one the long tail needs.
- **To check before anything relies on it:** the INGR → INGESTION mapping, incl. the gold BIO export
  (`trifecta_annotation/adapters/gold_bio_export.py`) and any eval that maps English gold to Dutch frames.

#### Checked (4 Dec): the INGR → INGESTION mapping is real and reaches the gold

- Code: `trifecta_annotation/adapters/inception_tsv.py` treats `INGR_Material_LU` as an INGESTION frame trigger
  (`_FRAME_LU_MARKERS`, l. 34) and maps `INGR_Food_Product` → `INGESTION_Food_Patient` (l. 63). The guidelines tell
  annotators to put `INGR_Material_LU` on the food token itself, and `_infer_frame` takes the frame on the target
  first, so every ingredient-annotated food becomes INGESTION with **itself as lexical unit** (gold rows like
  *egg | egg*). Mirrored in `gold_bio_export.py` (l. 70) and a `schemas.py` alias (l. 159).
- Raw exports (scratchpad `ingr_check.py`, removing `INGR_*` layers and re-inferring):
  - Dutch (57 files): 1,415 INGESTION targets, **82 remain INGESTION**; 958 become COOKING_CREATION, 285 NONE,
    90 CURE/PRESERVING.
  - English (81 files): 907 INGESTION targets, **166 remain**; 306 COOKING_CREATION, 393 NONE.
- **Hand gold** (`trifecta_gold`, 1,674 rows): 1,237 rows come from INCEpTION; 383 of its 475 INGESTION rows are
  INCEpTION imports, marked gold with no review flag. By the raw-export ratio most are ingredient annotations.
  ~~So INGESTION per-frame scores (e.g. F1 0.83) were measured largely on ingredient rows~~ — wrong: the
  published gold evals contained no INCEpTION rows (see `GOLD_INGR_FIX.md`, correction). Also affected: IAA-agreed gold (`inception_nl_v2_iaa_agreed_gold`: INGESTION 197 of 394), Step B silver for
  GijsBERT (`scripts/export_gijsbert.py`), Step C span export (`stepc_span_export.py`).
- Smaller collapses in the same map: `COOKING_CREATION_Cook` → Method, `PR_Agent` → `PR_Medium`, `CURE_Patient` →
  `CURE_Food_Treatment`.
- **Not fixed.** Re-importing changes frozen gold and every INGESTION number built on it; decision for Rik. The
  ingredient annotations themselves are exactly the item-level gold the long tail lacks (thousands of
  `INGR_Material_LU` spans, NL and EN).

**Fixed 4 Dec:** see `plans/steps/GOLD_INGR_FIX.md`.
