# Two-sided multilingual vocabulary (5 Dec 2026)

## Why

Rik, 5 Dec, after the gold re-eval (`GOLD_INGR_FIX.md`): "shouldn't we do a two sided multilingual approach now?"

- Half the gold is English (829 of 1,674 rows, INCEpTION snippets). These rows came in through the annotation
  export, not the harvest, so they never touched the vocabulary.
- The current bridge is one-sided: the glossary (100 entries) maps English to a Dutch concept. Through it 317
  English gold rows get a frequency, and that frequency is the frequency of the *Dutch concept*.
- English rows score about 0.2 higher in Step B than Dutch ones, so a mixed gold score mixes two populations.

## The English side already exists (Trifecta event)

`~/develop/Trifecta-event` (logical names `event_en_food_terms`, `event_en_works`):

- **77 English works**, 1724–1982, genres REC 19 / MED 17 / PR 16 / TRAV 14 / HOU 13. They are open access,
  mostly Project Gutenberg (Rik), so the full texts can be fetched.
- English MacBERTh model output: 212,656 annotated sentences (`food_explorer/df_food_clean_lemm.tsv.zip`).
- `food_categories_mapping.tsv`: **21,690 English terms** with WordNet synset (17,154 filled), category and
  mention counts per role. 19,795 terms occur < 10 times.
- Coverage of the English gold targets: **769 of 829 (93%)**, against 317 via our glossary. Missing: verbs (*bake,
  drying*) and old English spellings (*soop, ragoo, spinage, syrrup, pippens*).

| | Dutch | English |
|---|---|---|
| corpus | DBNL / KB / VOC | 77 event works (Gutenberg) |
| vocabulary | thesaurus (from a word list) | 21,690 terms (from the model, WordNet-linked) |
| frequencies | thesaurus matches | model mentions; raw counts after step 2 |
| link | glossary, 100 entries | WordNet synsets → Dutch WordNet (to test) |

The two vocabularies come from opposite initial views: list-bound (Dutch) and model-bound (English). A list
misses what nobody wrote down; a model misses what it never saw. Comparing them is the structural question of
`LONG_TAIL.md`, not a side issue.

## Steps

1. **Evaluate by language** (`scripts/gold_reeval_report.py`). Every gold eval reports Dutch and English
   separately. English frequency bands come from the event term list, Dutch ones from the thesaurus lookup.
   Status: see below.
2. **Fetch the 77 works** (Gutenberg first) and count raw frequencies of the English terms. Then both sides
   are counted on the full text, not on what a model or a list found. Before downloading, check the
   licence/terms per source; scratch only, registered in the manifest.
   **Dutch Gutenberg too** (Rik, 5 Dec: "Gutenberg may have better text representation"). Checked against the
   Gutenberg catalogue (1,126 Dutch texts):
   - Missing cookbooks: Davidis, *Keukenboek* 5th pr. 1873 (#37790); Valk-Heijnsdijk, *De Vegetarische Keuken*
     4th pr. c. 1921 (#25139).
   - Missing travel, relevant to the Indies gap: the whole series *De Aarde en haar Volken* 1868–1917 (157 issues,
     29 on Asia: Java, Sumatra/Atjeh, Molukken, Zuid-Celebes, Vorstenlanden; one register, the whole world); A. de Wit, *Natuur en Menschen in Indië*; Jongejans,
     *Uit Dajakland*; Perelaer; Bontekoe's *Journael*; Stedman, *Reize naar Surinamen* parts 2–4 (we have part 1).
   - Already in, but better on Gutenberg: *Visser's* 1911 (#57495), same edition. Our re-OCR has 458 words split
     by line-break hyphens (*peter-selie*, invisible to matching), Gutenberg 4; the HTML marks 384 headings
     (recipe titles: the recipe as unit). *Nieuw volledig Oost-Indisch kookboek* (#64339) is **a different book**, not another edition (corrected 5 Dec):
     by J. M. J. Catenius-van der Meijden (also the author of *Visser's*), Van Dorp, preface Jan 1902; 1,158 headings.
     Our KB copy is the anonymous *Oost-Indisch kookboek*, 15th printing 1913 (same publisher), which exists only as
     our OCR. So #64339 is a missing cookbook to add; the earlier comparison of Indies terms (1,061 vs 463) compared
     two books and says nothing about OCR loss. Lineage: the anonymous title in its 2nd (1870) and 15th (1913)
     printing, and Catenius as author of two Indies books (1902, 1911).
   - **Fetching (5 Dec):** `scripts/fetch_gutenberg_nl.py` → scratch `gutenberg_nl` (183 texts: 157 series, 17
     travel, 5 medicine, 4 cookbooks; .txt + HTML; `selection.csv` with kind and region).
   - Rule: where a proofread Gutenberg text exists, prefer it over OCR; take the HTML, not the .txt, for the headings.
   - **Gold for cookbook PDF processing** (Rik, 5 Dec). Visser 1911 is the same edition in Gutenberg HTML and in our
     re-OCR, so the 384 Gutenberg headings are gold recipe boundaries for the OCR text. Any recipe segmenter for
     the KB / Google Books / LDK cookbook PDFs (no Gutenberg version) is scored against it first: boundaries found,
     missed, invented. Same for de-hyphenation (458 split words, the Gutenberg text says what the join should be).
     Validate as sequence and position (typography carries the structure), not by heading regex counts.
3. **A two-column thesaurus** (Rik, 5 Dec): one row per concept, a Dutch column and an English column, each holding
   that language's labels and variants (historical spellings included), plus each side's frequency. Not a
   translation table: a concept may have only one side filled, and that is information (what one corpus has and
   the other lacks). Seeds: the thesaurus (Dutch), the event term list (English), the glossary (100 links).
   Candidate links via WordNet synset → Open Dutch WordNet / Open Multilingual Wordnet; Rik reviews a sample.
   The matcher then reads both columns, so an English row is normalised to the same concept as a Dutch one.
4. **Compare the two initial views**: per category, which concepts only one side has; the English long tail
   (< 10 mentions) as candidates for Dutch concepts that the thesaurus lacks.

Gate: Rik reads step 1 and the link sample in step 3 before step 4.

## Step 1 result (5 Dec; `scripts/gold_reeval_report.py`, `docs/evidence/gold_ingr_fix/reeval_report.html` §5)

Language per row from the context's function words, unclear rows via the export path (811 of 829 agree with it).
Step B, new predictions against repaired gold:

| | rows | accuracy | NONE recall | against old gold |
|---|---|---|---|---|
| English | 746 | **0.70** | 0.03 (29 NONE rows) | 0.57 |
| Dutch | 635 | **0.57** | 0.27 | 0.38 |

- The old eval set had 1 English row: **published gold scores were Dutch-only**.
- The model almost never says NONE in English (1 of 29).
- By frequency (English: event mention counts; Dutch: thesaurus): English < 100 mentions 0.58 (60 rows) against
  0.75 for 100–9,999: **a frequency effect shows up on the English side**, where the gold does have rare words. Dutch
  is too thin below 100 (15 rows) to say. Unmatched targets score lowest in both languages (0.42 / 0.49).
- English and Dutch frequencies are on different scales (model mentions in 77 works vs list matches in the Dutch
  corpus); compare bands within a language, not across.

## Step 3, first round: three English renderings (5 Dec; `scripts/two_sided_translate_compare.py`)

Input: 795 concepts (scratch `two_sided_vocab`: `deepl_input.*`; kept off the public repo, 5 Dec, label + type + 3 alt labels as context).
DeepL (Rik, paid), Haiku (blind to `Eng_translation`), the thesaurus's own `Eng_translation` (322 concepts).

| | agree |
|---|---|
| DeepL – Haiku (795) | 57% |
| DeepL – existing (322) | 64% |
| Haiku – existing (322) | 70% |

Agreement is up to case, plural, spacing, spelling variant (word by word, ≥ 0.8 similar, same first letter or
j/g, c/k, i/y: *Cadix/cadiz*, *jenever/genever*; Rik: a variant is not a difference) or a shared WordNet synset.

- 425 concepts agree; **335 agree and are found in the English event vocabulary**: candidate links with an
  English frequency. Found in the event list: existing 200/322, DeepL 410, Haiku 500.
- Error profiles differ, which is what makes the comparison useful:
  - **DeepL is literal and leaves unknown historical words untranslated** (*bastaert, beatilles, blancmengier,
    bipeper*), and goes wrong on compounds and plants (*alantwortel* → parsnip, should be elecampane;
    *boom-olie* → tree oil, should be olive oil; *katjang pandjang* → long peanut, should be yardlong bean).
  - **Haiku knows more historical cookery but guesses** (102 low confidence): *beuling* → bleak (blood sausage),
    *bigge* → barley (piglet), *hom* → hop (milt), *zwoord* → swordfish (pork rind).
  - Many remaining disagreements are near-synonyms (anise/aniseed, pickle/gherkin, bouillon/broth): one concept,
    two English labels; both can go in the English column.
- Review file for Rik: scratch `two_sided_vocab/translations_compared.xlsx` (column `problem`: 223 rows flagged,
  8 known errors checked by hand in red; disagreements first; column `rik_english`). Kept off the public repo.

## Parallel texts: English works with a Dutch translation (checked 6 Dec)

Rik: "are there any translations of english texts available full text that we could compare against? … partial is
good as well." Uses: (1) tagger consistency across languages on aligned passages, no annotation needed;
(2) projecting English annotations onto the aligned Dutch sentences (silver Dutch training data); (3) word links for
the two-column thesaurus from historical usage in context, not from DeepL.

None of the 77 event works has a Dutch translation on Gutenberg (surname match against the Dutch catalogue).
Found elsewhere:

| work | English | Dutch | status |
|---|---|---|---|
| Stedman, *Narrative … Surinam* (1796; not an event work) | Gutenberg #65715, #69441 (2 vols) | *Reize naar Surinamen* 1799–1800, Gutenberg #8096–8099 (in `gutenberg_nl`) | **both sides full text, proofread: start here** |
| Pfeiffer, *A Woman's Journey Round the World* (event work, 1851) | in the event corpus | *Reis eener vrouw rondom de wereld*, 1852, 2 vols, Gorinchem: Noorduyn | Dutch exists; full text to find (Delpher / Google Books). Both translated from the German *Eine Frauenfahrt um die Welt* (1850) |
| Buchan, *Domestic Medicine* (event work, 1791; in the English INCEpTION export) | in the event corpus | *Huislyke geneeskunde*, 2nd pr. Utrecht: Van den Brink 1780 (STCN) | Dutch exists; full text to find. English annotations exist, so projection is possible |
| Cheyne, *An Essay of Health and Long Life* (event work, 1724) | in the event corpus | *Eene proeve om gezond en lang te leeven*, Amsterdam: Wetstein & Smith 1727, reissued Tirion 1734 (STCN; tr. J. de Witt, "corrected and enlarged") | Dutch exists; full text to find |
| Chomel, *Dictionnaire oeconomique* (French 1709) | Bradley, *Dictionaire Oeconomique*, 1725 (HathiTrust full view, Wellcome, ECCO) | *Huishoudelyk woordboek* 1743 (in our corpus) | three-way; Dutch expanded, so partial overlap; fits the planned lineage study |
| Lumholtz, *Through Central Borneo* (1920) | Gutenberg #7489 | not found ("Ons mooi Indië: uit Dajakland", Meulenhoff 1922, is Jongejans, #62550, not Lumholtz) | no |
| Lind, *Treatise of the Scurvy* (1753) | | not found | no |

**Full texts (6 Dec):** Pfeiffer's Dutch has page images on HathiTrust (Online Books Page); for Buchan (1780) and
Cheyne (1727/1734) no online scan found by web search. **Parked (Rik, 6 Dec: "it is an impression, but I don't
feel like chasing obscure texts now").** Stedman is the impression: ~690 of the 2,671 good pairs mention food (rough
count, top-1,500 event terms). It measures cross-language consistency, not correctness, in one genre; the evidence
for the tagger comes from the Dutch blocks, the cascade gold as outside test and the paper's English folds.

**Buchan aligned (6 Dec; Rik downloaded *Huislyke geneeskunde* 1780, Google Books PDF, 549 pp., text layer;
`scripts/parallel_buchan.py` → scratch `parallel_texts/buchan/`).** English = the annotated INCEpTION excerpt
(1791 edition, 1,479 sentences), so the English spans can be projected onto the Dutch.
- The translation is close and the OCR usable: best pairs 0.89–0.92 and word for word (*Children may be hurt by too
  little as well as too much food* / *Kinderen kunnen zo wel door te weinig als door teveel voedzel benadeeld worden*).
- Method: 165 anchors (best match ≥ 0.75, monotonic through the book); every other English sentence is matched
  inside the Dutch stretch between its anchors, kept at ≥ 0.55. (A first version that took 0.5 as anchor failed:
  0.57 is the median best match, i.e. noise.) 405 English sentences paired, 367 at ≥ 0.6; sample of 8 between
  anchors: 7 right, 1 partly.
- Coverage: English sentences 0–520 (food of children, aliment, diseases) ~75% matched; 600–1,478 none. That part
  is Buchan's dispensatory (conserves and preserves, syrups, wheys, wines, vinegars, decoctions): the most
  food-heavy part, and **not in this PDF, which is volume 1 ("EERSTE DEEL")**. Next: the later volume (Rik).
**Cheyne aligned (6 Dec; Rik downloaded *Eene proeve om gezond en lang te leeven* 1727, Google Books, 557 pp.;
`parallel_buchan.py --work cheyne` → scratch `parallel_texts/cheyne/`).** English = the event model output for book44:
1,109 MacBERTh-labelled food sentences (silver labels that can be projected; no plain English text needed).
182 anchors; 665 English sentences paired (60%), 585 at ≥ 0.6; coverage along the book except sentences 100–200 and
the end. Noisier than Buchan (sample of 8: 6 right, 2 off): De Witt's enlarged translation carries footnote markers
and Latin notes inline, and the OCR picks up running heads mid-sentence (*168 Proeve om Gezond en*). Cleaning the
Dutch (drop "(a)"-style markers and running heads) would help before projection.
- Dutch title of Cheyne for the search: *Eene proeve om gezond en lang te leeven* (tr. J. de Witt, Amsterdam:
  Wetstein & Smith 1727; reissue Tirion 1734).

**Stedman aligned (6 Dec; `scripts/parallel_stedman.py` → scratch `parallel_texts/stedman/aligned.tsv`).** English
fetched (Gutenberg #65715, #69441). Chapters by number (30 each; the Dutch part 4 has a translator's appendix with
its own chapters, cut off), then sentences by LaBSE similarity with 1-1 / 1-2 / 2-1 beads and skips.
- 4,101 sentence pairs; 2,671 with similarity ≥ 0.6. Dutch has ~40% more sentences: the translator splits long
  English sentences (2,642 of the beads are 1 English : 2 Dutch); 614 Dutch sentences have no English counterpart.
- Hand check of 20 random pairs ≥ 0.6: 17 right, 3 partly (same passage, abridged or reworded), 0 wrong.
  The translation is free: *close to the trunk* becomes *dicht by den top*; good for meaning-level comparison, and a
  warning for projecting annotations (check the projected span exists in the Dutch).
- Weak chapters: 19 (mean 0.35; the Dutch chapter has 391 sentences against 157, the boundary probably differs) and
  30 (0.33; the English chapter carries the endnotes). To fix before using those two.

## Next (in order)

1. **Rik:** review `translations_compared.xlsx`: the red rows and "all three differ" (52) first; fill `rik_english`.
2. **Dutch Gutenberg in the corpus:** HTML → text with headings kept; add Davidis, Valk-Heijnsdijk, Catenius
   *Nieuw volledig*, the series and the travel texts to the harvest (genre/regime per text: cookbooks RECIPE,
   series TRAVEL); replace the Visser OCR by the Gutenberg text.
3. **Visser as gold:** score de-hyphenation and recipe segmentation of the OCR against the Gutenberg version
   before touching the other cookbook PDFs.
4. **Build the two-column thesaurus** from the reviewed links: Dutch labels and variants | English labels and
   variants | frequency per side; WordNet → Open Dutch WordNet as a second link source for the concepts without
   an agreed translation. Then the matcher reads both columns.
5. **English full texts:** the 77 event works (licence per source first), raw counts for both sides.
6. **Compare the two initial views** (step 4 above), after Rik's gate.
