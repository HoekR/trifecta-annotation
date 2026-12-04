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
