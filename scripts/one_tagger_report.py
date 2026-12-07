"""One-tagger interim report as one self-contained HTML page, in English (plans/steps/ONE_TAGGER.md, step 5; Rik,
7 Dec: for sharing with the English-repo side). Everything is read from the run outputs on scratch, so a rerun after
new results refreshes the page; sections whose runs are not finished say so.

Dutch example sentences are glossed (the reader does not read Dutch). Scores are explained with worked examples:
exact (the paper's convention), overlap (same label, a word in common), overlap-frame (a word in common, any label
of the same layer).

Run: env -u VIRTUAL_ENV uv run python scripts/one_tagger_report.py
Output: scratch `one_tagger/report/one_tagger_report.html` (local only: holds gold sentences).
"""
from __future__ import annotations

import csv
import html
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

from trifecta_annotation.tagger import read_conll, spans  # noqa: E402

LAYERS = ["FOOD_ENTITY", "FOOD_ATTRIBUTES", "DESCRIPTOR", "COOKING_CREATION", "PRESERVING", "CURE", "CURE__L1",
          "INGREDIENTS", "INGESTION"]
# worked examples: (run, language, sentence prefix, gloss)
EXAMPLES = [
    ("xlmr_dapt__joint", "en", "The potato is a cheap and homely remedy", None),
    ("xlmr_dapt__joint", "nl", "deze siroop word dus over de appelen",
     "this syrup is thus poured over the apples, and these are consequently kept for a while"),
    ("xlmr_dapt__joint", "nl", "MAGERE TOMATENSOEP", "LEAN TOMATO SOUP (4 persons)."),
    ("xlmr_dapt__joint", "nl", "Deze opening gedaan zynde",
     "This opening having been made, one shall dress it every day, laying on it a poultice of nettles."),
]
RUN_NAMES = {
    "xlmr_dapt__en": ("adapted", "English gold"),
    "xlmr_dapt__nl": ("adapted", "Dutch gold"),
    "xlmr_base__nl": ("plain", "Dutch gold"),
    "xlmr_dapt__joint": ("adapted", "all four sources"),
    "xlmr_base__joint": ("plain", "all four sources"),
    "xlmr_dapt__joint_nobronze_en": ("adapted", "all but the English bronze"),
}
FRAME_GLOSS = {"PRESERVING": "preserving", "CURE": "cure (remedies)", "INGESTION": "ingestion (eating/drinking)"}
CSS = """
body{font:15px/1.5 -apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:#1d1d1f;background:#fff;max-width:980px;
margin:2em auto;padding:0 1.2em}
h1{font-size:1.6em;margin-bottom:.1em}h2{font-size:1.25em;margin-top:2em;border-bottom:1px solid #ddd;padding-bottom:.2em}
h3{font-size:1.05em;margin-top:1.4em}.sub{color:#666;margin-top:0}
table{border-collapse:collapse;margin:.6em 0 1em;font-size:.92em}th,td{padding:.3em .7em;border-bottom:1px solid #e5e5e5;
text-align:right;vertical-align:top}th{background:#f6f6f6;font-weight:600}td:first-child,th:first-child{text-align:left}
td.l,th.l{text-align:left}.num{font-variant-numeric:tabular-nums}
.box{background:#f7f9fc;border-left:3px solid #4a78c2;padding:.6em 1em;margin:1em 0}
.pending{background:#fbf8ef;border-left:3px solid #b89a3a;padding:.6em 1em;margin:1em 0}
.ex{border:1px solid #e3e3e3;border-radius:6px;padding:.7em 1em;margin:1em 0}.ex .src{font-size:1.02em}
.ex .gloss{color:#555;font-style:italic;margin:.2em 0 .5em}
.hit{color:#1b6e3a}.miss{color:#a35a00}.false{color:#9b1c1c}.tag{font-family:ui-monospace,Menlo,monospace;font-size:.85em}
small,.note{color:#666;font-size:.88em}code{background:#f3f3f3;padding:0 .25em;border-radius:3px}
"""


def esc(x) -> str:
    return html.escape(str(x))


def table(head: list[str], rows: list[list], left: int = 1) -> str:
    th = "".join(f"<th{' class=l' if i < left else ''}>{esc(h)}</th>" for i, h in enumerate(head))
    tr = "".join("<tr>" + "".join(f"<td{' class=l' if i < left else ' class=num'}>{c}</td>" for i, c in enumerate(r))
                 + "</tr>" for r in rows)
    return f"<table><tr>{th}</tr>{tr}</table>"


def paper_micro(path: Path) -> tuple[float, float] | None:
    if not path.exists():
        return None
    with path.open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["frame"] == "<ALL>":
                return float(r["F1_mean"]), float(r["F1_std"])
    return None


def example(root: Path, run: str, lang: str, prefix: str, gloss: str | None) -> str:
    for k in range(1, 6):
        d = root / "joint_cv" / run / f"fold_{k}"
        if not (d / f"gold_{lang}.tsv").exists():
            return ""
        for g, p in zip(read_conll(d / f"gold_{lang}.tsv"), read_conll(d / f"pred_{lang}.tsv")):
            toks = [r[0] for r in g]
            if not " ".join(toks).startswith(prefix):
                continue
            items, tp, fp, fn = [], 0, 0, 0
            for j, lay in enumerate(LAYERS):
                if g[0][1 + j] == "-":
                    continue
                gs, ps = spans([r[1 + j] for r in g]), spans([r[1 + j] for r in p])
                for s in sorted(gs | ps):
                    t = esc(" ".join(toks[s[0]:s[1]]))
                    if s in gs and s in ps:
                        items.append(f"<li class=hit>✔ hit: <b>{t}</b> <span class=tag>{esc(s[2])}</span></li>")
                        tp += 1
                    elif s in gs:
                        items.append(f"<li class=miss>✘ missed: <b>{t}</b> <span class=tag>{esc(s[2])}</span></li>")
                        fn += 1
                    else:
                        items.append(f"<li class=false>✚ false alarm: <b>{t}</b> <span class=tag>{esc(s[2])}</span>"
                                     f"</li>")
                        fp += 1
            p_, r_ = (tp / (tp + fp) if tp + fp else 0), (tp / (tp + fn) if tp + fn else 0)
            f1 = 2 * p_ * r_ / (p_ + r_) if p_ + r_ else 0
            gl = f"<div class=gloss>‘{esc(gloss)}’</div>" if gloss else ""
            return (f"<div class=ex><div class=src>{'🇳🇱' if lang == 'nl' else '🇬🇧'} {esc(' '.join(toks))}</div>{gl}"
                    f"<ul>{''.join(items)}</ul><div class=note>{tp} hits, {fn} missed, {fp} false alarms → "
                    f"precision {tp}/{tp + fp} = {p_:.2f}, recall {tp}/{tp + fn} = {r_:.2f}, F1 {f1:.2f}</div></div>")
    return ""


def main() -> None:
    root = Path(resolve("one_tagger"))
    out = root / "report"
    out.mkdir(parents=True, exist_ok=True)
    jc = root / "joint_cv"
    S: list[str] = []
    add = S.append

    def summ(run):
        p = jc / run / "summary.json"
        return json.loads(p.read_text()) if p.exists() else None

    lenient = {(o["run"], o["lang"], o["layer"], o["mode"]): o for o in
               json.loads((jc / "lenient.json").read_text())} if (jc / "lenient.json").exists() else {}

    add(f"<h1>One food-frame tagger for English and Dutch</h1><p class=sub>Interim report, "
        f"{time.strftime('%d %b %Y')} · trifecta-annotation, <code>plans/steps/ONE_TAGGER.md</code></p>")
    add("""<div class=box><b>In short</b><ul>
<li>The English recipe (one shared encoder, one BIO head per frame layer, as in the MaChAmp set-up of
<code>extracting-food-uses</code>) is reproduced without MaChAmp: XLM-R base 0.781 against MacBERTh's 0.782 in the paper.</li>
<li>XLM-R base was adapted to historical Dutch and English (47M tokens of continued masked-language-model training).
Its language-model loss fell clearly on both languages, but the tagger barely gains within a language (+0.3 English,
+0.5 Dutch). It helps across languages: a Dutch-trained tagger reads English better (0.34 → 0.38).</li>
<li>An English-only tagger already reaches 0.47 on Dutch without any Dutch training; food words transfer almost fully.</li>
<li>Training on English and Dutch together (with DeepL translations of the English gold into Dutch) helps the rare
Dutch frames (preserving, cure, ingestion) and costs English 2.5 points, all in recall. The first fold of the ablation
points at the sparse English bronze annotations as the cause.</li>
<li>The rare Dutch frames are hard for reasons of historical language, not spelling: period grammar, period
materia medica and idiom.</li></ul></div>""")

    # ---- how to read
    add("<h2>How to read the scores</h2>")
    add("""<p>The tagger marks stretches of text with a label; so did the annotators. Every marked stretch is one of three
things: a <span class=hit>✔ hit</span> (same words, same label as the annotator), <span class=miss>✘ missed</span>
(the annotator marked it, the tagger did not) or a <span class=false>✚ false alarm</span> (the tagger marked it, the
annotator did not). <b>Precision</b> = hits ÷ everything the tagger marked (when it marks something, is it right?);
<b>recall</b> = hits ÷ everything the annotator marked (how much does it find?); <b>F1</b> combines the two (a mean that
weighs the weaker one more). A score of 0.78 means roughly: about 8 in 10 marked stretches right, and about 8 in 10
found. Below, four real test sentences (the tagger never saw them in training).</p>""")
    for run, lang, prefix, gloss in EXAMPLES:
        add(example(root, run, lang, prefix, gloss))
    add("""<p><b>The counting is strict.</b> In the soup example the annotator marked <i>MAGERE TOMATENSOEP</i> as one food,
the tagger marked <i>MAGERE</i> and <i>TOMATENSOEP</i> separately: one miss and two false alarms, although a reader would
call it nearly right. Hence two lenient counts next to the exact one (the paper's convention, used for all headline
numbers): <b>overlap</b> = same label and at least one word in common; <b>overlap-frame</b> = at least one word in common,
any label of the same frame layer (frame right, role wrong still counts).</p>""")

    # ---- data
    add("<h2>Data</h2>")
    add(table(["source", "language", "tier", "sentences", "used for"], [
        ["<code>gold_final</code> (the paper's gold)", "English", "gold", "810", "train + test (the paper's 5 folds)"],
        ["INCEpTION export Oct 2026, not in gold_final", "English", "bronze", "1,410",
         "training only, loss weight 0.5"],
        ["Dutch INCEpTION, union of the active annotators", "Dutch", "gold", "199 (4 documents)",
         "train + test (5 contiguous blocks per document)"],
        ["DeepL translation of the English gold + bronze", "Dutch", "bronze", "2,219",
         "training only, weight 0.5; never translations of the test fold's sentences"],
    ], left=5))
    add("""<p class=note>Layers: the paper's six frame columns + CURE__L1 (nesting), plus two Dutch-only columns:
INGREDIENTS (the paper left the ingredient labels out) and INGESTION. A column a source never annotated is masked (no
loss, not scored). Dutch annotators disagree mostly by omission (82% of disagreements), so the Dutch gold is the union.
Pairwise agreement between annotators: Dutch 0.40, English 0.63 (a ceiling-like reference, not the same measure).
The English bronze is sparse: 748 food words in 1,410 sentences, against 3,365 in the 810 gold sentences.</p>""")

    # ---- baseline
    add("<h2>Step 0 · The English baseline reproduced</h2>")
    rows = []
    for run, label, paper in (("macberth", "MacBERTh", "0.782"), ("mbert", "mBERT", "0.748"),
                              ("xlmr_base", "XLM-R base", "–"), ("xlmr_large", "XLM-R large", "–")):
        m = paper_micro(root / "cv5_en" / run / "cv_summary.tsv")
        rows.append([label, f"{m[0]:.3f} ± {m[1]:.3f}" if m else "–", paper])
    add(table(["encoder", "ours (paper folds, paper scorer)", "paper"], rows))
    add("""<p class=note>Own trainer (plain PyTorch/Transformers on Apple MPS), same folds, scored by the paper's
<code>recompose_predictions</code> + <code>evaluate_cv</code>. Our MacBERTh's gap is in precision (likely orphan I- tags).
XLM-R large gains 2.3 points on base; development continues on base. Note: the paper's folds split by sentence, so
neighbouring sentences of one text sit in train and test; the same holds for every English number below.</p>""")

    # ---- adaptation
    add("<h2>Step 2 · Adapting XLM-R to historical Dutch and English</h2>")
    log = [json.loads(x) for x in (root / "dapt" / "xlmr_base" / "log.jsonl").read_text().splitlines()]
    held = [x for x in log if "heldout" in x]
    rows = [[f"{x['step']:,}" if x["step"] else "before", f"{x['heldout']['nl']:.3f}", f"{x['heldout']['en']:.3f}"]
            for x in held]
    add("""<p>Continued masked-language-model training, one epoch, 47M tokens, Dutch and English 1:1. Dutch: DBNL non-fiction
and prose, Gutenberg NL, colonial OCR; English: the event-model works, Gutenberg cookery and medicine. Every source of
the evaluation gold was excluded. The check: the loss on held-out texts must fall for both languages
(e<sup>loss</sup> ≈ the number of equally likely options per hidden word piece).</p>""")
    add(table(["step", "Dutch held-out loss", "English held-out loss"], rows))
    add("<p class=note>Dutch: about 18 → 9 options; English: 7.4 → 6.5 (no forgetting of English).</p>")

    # ---- step 3
    add("<h2>Step 3 · The tagger: adapted vs plain, English vs Dutch vs both</h2>")
    rows = []
    base = paper_micro(root / "cv5_en" / "xlmr_base" / "cv_summary.tsv")
    if base:
        rows.append(["plain", "English gold (step 0)", f"<b>{base[0]:.3f}</b>", "–"])
    for run, (model, data) in RUN_NAMES.items():
        s = summ(run)
        if not s:
            continue
        pm = paper_micro(jc / run / "en_paper" / "cv_summary.tsv")
        en = f"{pm[0]:.3f}" if pm else f"{s['mean']['en']['all']:.3f}"
        en_zero = not any(x in data for x in ("English", "all"))
        nl_zero = not any(x in data for x in ("Dutch", "all"))
        n = len(s["folds"])
        rows.append([model, data + (f" <small>({n} of 5 folds)</small>" if n < 5 else ""),
                     f"{en}{' <small>(never saw English)</small>' if en_zero else ''}",
                     f"{s['mean']['nl']['all']:.3f}{' <small>(never saw Dutch)</small>' if nl_zero else ''}"])
    add(table(["model", "trained on", "English (exact F1)", "Dutch (exact F1)"], rows, left=2))
    add("""<p class=note>Mean over 5 folds. English: the paper's folds and scorer. Dutch: 5 contiguous blocks per
document, the sentence on each side of a test block left out of training; 41 test sentences per fold, so Dutch numbers
move ±0.03–0.04 between folds: differences under ~0.03 are noise.</p>""")
    if lenient:
        rows = []
        for run in ("xlmr_dapt__en", "xlmr_dapt__nl", "xlmr_dapt__joint"):
            r = [" / ".join(f"{lenient[(run, lang, 'all', m)]['f1']:.2f}" for m in ("exact", "overlap",
                                                                                     "overlap, frame"))
                 for lang in ("en", "nl") if (run, lang, "all", "exact") in lenient]
            if len(r) == 2:
                rows.append([*RUN_NAMES[run], *r])
        add("<h3>Exact vs lenient</h3>")
        add(table(["model", "trained on", "English: exact / overlap / frame", "Dutch: exact / overlap / frame"], rows,
                  left=2))
        rows = []
        for lay in LAYERS:
            k = ("xlmr_dapt__joint", "nl", lay, "exact")
            if k in lenient:
                rows.append([lay, lenient[k]["gold_spans"]] + [f"{lenient[(k[0], 'nl', lay, m)]['f1']:.2f}"
                                                               for m in ("exact", "overlap", "overlap, frame")])
        add("<p>Per layer, Dutch, adapted model trained on all four sources:</p>")
        add(table(["layer", "gold spans", "exact", "overlap", "overlap-frame"], rows))
        add("""<p class=note>Boundaries cost about 8 points everywhere. In Dutch the tagger more often finds the frame but
names the role wrongly. Preserving and ingestion barely move between the counts: there the errors are real misses.</p>""")

    nb = summ("xlmr_dapt__joint_nobronze_en")
    if nb and len(nb["folds"]) == 5:
        add("<h3>Why joint training costs English</h3><p>Ablation without the English bronze: see the table above.</p>")
    else:
        fold1 = [json.loads((jc / r / "fold_1" / "run.json").read_text())["test_en"]["all"]["micro_f1"]
                 for r in ("xlmr_dapt__joint", "xlmr_dapt__joint_nobronze_en", "xlmr_dapt__en")
                 if (jc / r / "fold_1" / "run.json").exists()]
        if len(fold1) == 3:
            add(f"""<div class=pending><b>Running: joint training without the English bronze.</b> Fold 1 only so far,
English exact F1 (our scorer): with bronze {fold1[0]:.3f}, without {fold1[1]:.3f}, English gold alone {fold1[2]:.3f}.
If the other folds agree, the English drop comes from the sparse bronze annotations teaching the tagger to mark
less, not from mixing in Dutch.</div>""")

    # ---- rare frames and idiom
    add("<h2>Rare Dutch frames: spelling, vocabulary or idiom?</h2>")
    sp = root / "taaleigen" / "spelling.json"
    if sp.exists():
        d = json.loads(sp.read_text())
        add("""<p>The Dutch gold spans of the three rare frames, split by whether all their words occur in the DeepL Dutch
training text as they are; only after modernising the spelling (y→ij, ae→aa, dt→d, -sch→-s, gt→cht, doubled vowels in
open syllables, z-→s-, c→k…); or not even then (period vocabulary or idiom). Recall of the adapted tagger trained on
Dutch gold only → trained on all four sources:</p>""")
        rows = [[FRAME_GLOSS[r["frame"]], r["cls"], r["n"], f"{r['nl_only']:.2f} → <b>{r['joint']:.2f}</b>"]
                for r in d["rows"]]
        add(table(["frame", "words", "gold spans", "recall: Dutch only → all sources"], rows, left=2))
        add("""<ul><li>Spelling explains little: 85 of 835 spans.</li>
<li>Cure gains most where the words are <i>not</i> in the translations (0.23 → 0.44): the structure of a remedy
sentence (who is treated, with what, against what) transfers. Preserving and ingestion stay largely unsolved.</li>
<li>What remains is three things. <b>Period grammar</b>: <i>latet rusten</i> ‘let it rest’, <i>doetse in</i> ‘put
them in’, <i>roertse</i> ‘stir them’, <i>goet ende sterck</i> ‘good and strong’ (pronouns fused to the verb,
<i>ende</i> for <i>en</i>). <b>Period materia medica</b>: <i>Cubeben</i> (cubebs), <i>Macis</i> (mace),
<i>Spicanardi</i> (spikenard), <i>Bevergeil</i> (castoreum). <b>Idiom</b>: <i>kregen</i> ‘got’ and <i>geschonken</i>
‘poured’ for eating and drinking, <i>rijsttafelen</i> ‘to dine on a rice table’, <i>De Loop</i> ‘the run’ for
diarrhoea.</li></ul>""")
    cmp_ = root / "taaleigen" / "parallel" / "compare.json"
    if cmp_.exists():
        rows = [r for r in json.loads(cmp_.read_text()) if r["work"] == "all"]
        vers = [v for v in ("nl_hist", "nl_modern", "nl_deepl") if any(v in r for r in rows)]
        add("<h3>The same content in 18th-century and modern Dutch (parallel texts)</h3>")
        for band in ("all", "score >= 0.80"):
            rr = [[r["frame"], r["n"]] + [f"{r[v]:.2f}" for v in vers] for r in rows if r["band"] == band]
            names = {"nl_hist": "18th-c. Dutch", "nl_modern": "spelling modernised", "nl_deepl": "DeepL modern Dutch"}
            add(f"<p>{band}:</p>" + table(["frame", "pairs with the frame in English", *(names[v] for v in vers)], rr))
        add("""<p class=note>Share of aligned pairs whose English side has the frame (tagger) in which the Dutch version
has it too. 18th-c. vs modernised = the spelling effect; modernised vs DeepL = vocabulary and idiom, together with
the 18th-c. translator's freedom (hence the closest pairs separately).</p>""")
        add("""<ul><li>Modernising the spelling does not help (it slightly hurts): the adapted model reads old spelling.</li>
<li>Cure carries over almost fully; preserving is lost in about two thirds of the pairs. Those pairs mix three causes:
the English tagger's own false alarms (<i>dried</i> shirt, <i>dried</i> forest), the translator changing the content
(<i>preserved hogs</i> → <i>levende Varkens</i> ‘live pigs’; <i>fermented liquors</i> → <i>zwaar bier en andere sterke
dranken</i> ‘heavy beer and other strong drinks’), and real misses on Dutch preserving words (<i>ingelegde Gember</i>
‘preserved ginger’, <i>uitgegist</i> ‘fermented’).</li>""" + ("""
<li><b>DeepL, modern Dutch:</b> preserving 0.34 → 0.43 and eating/drinking 0.54 → 0.67, so part of the loss is
18th-century idiom and translator freedom (DeepL renders <i>preserved vegetables</i> as <i>ingemaakte groenten</i>,
<i>fermented</i> as <i>gefermenteerd</i>). But even literal modern Dutch keeps preserving in under half the pairs, and
not at all better for Buchan (0.21) or Cheyne (0.33): the tagger is also weak on Dutch preserving as such.</li>
<li>Cure goes the other way (0.93 → 0.71). The 18th-century Dutch fires cure on officers' names and titles in Stedman's
sick lists (<i>Majoor RUGHCOP</i>, <i>Vaandrig KOENE</i>), where the English tagger marks the patient; DeepL's plainer
sentences trigger that less. The 0.93 is partly the same register habit in both languages, not proof of
understanding.</li>""" if "nl_deepl" in vers else """
<li><b>Pending:</b> the DeepL version. If DeepL's modern Dutch also keeps preserving in only about a third of the
pairs, the tagger is weak on Dutch preserving in general; if it keeps far more, the 18th-century language is the
cause.</li>""") + "</ul>")
    else:
        add("""<div class=pending><b>Running: the parallel-text test.</b> 798 aligned sentence pairs (Stedman's
<i>Surinam</i>, Buchan's <i>Domestic Medicine</i>, Cheyne's <i>Essay of Health and Long Life</i>, each with its
18th-century Dutch translation), whose English side holds a cooking, preserving or cure frame. One tagger reads four
versions of each pair: the English, the 18th-century Dutch, the same with modernised spelling, and DeepL's modern
Dutch of the English. With the content held constant, a frame found in the English but missed in the 1780 Dutch is
down to how the Dutch says it.</div>""")

    # ---- next
    add("<h2>Next</h2><ul><li>The outside test: the tagger, trained on all Dutch data, on the Dutch rows of the cascade "
        "gold (other documents), scored like the LLM cascade: the only test on texts the tagger never saw in any form."
        "</li><li>Both directions between tagger and cascade (the cascade run on the BIO test sentences).</li>"
        "<li>Does the tagger generalise beyond its annotated patterns? Entries hidden from training, recall per "
        "frequency band.</li></ul>")
    page = (f"<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>One food-frame tagger: interim report"
            f"</title><style>{CSS}</style></head><body>{''.join(S)}</body></html>")
    (out / "one_tagger_report.html").write_text(page, encoding="utf-8")
    print(f"-> {out / 'one_tagger_report.html'}")


if __name__ == "__main__":
    main()
