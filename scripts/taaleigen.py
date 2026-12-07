"""Does the tagger's weakness on rare Dutch frames reflect Dutch idiom (taaleigen)? (plans/steps/ONE_TAGGER.md, step 3;
Rik, 7 Dec.)

`spelling`: the rare-frame gold spans of the Dutch block folds (PRESERVING, CURE, INGESTION) split three ways:
  - in DeepL:          every word of the span occurs in the DeepL Dutch training data as is;
  - spelling only:     it does after spelling modernisation (both sides modernised the same way, `modern()`);
  - vocabulary/idiom:  still not: period vocabulary or idiom, what translations cannot supply.
  Recall per class: adapted model trained on Dutch gold only vs on all four sources (step 3 runs, no retraining).

Parallel texts (the same content in 18th-c. Dutch and in English: Stedman, Buchan, Cheyne; scripts/parallel_*.py):
  `select`  aligned pairs with score >= --min-score whose English side holds a cooking, preserving or cure span
            (MacBERTh fold-1 tagger, CPU)
            -> parallel/pairs.jsonl, and the English side as .docx for DeepL (Rik translates; key "[P<id>]").
  `read-deepl <docx...>`  the DeepL Dutch back into pairs.jsonl.
  `tag --model <dir>`     the joint tagger on four versions of each pair: English; the historical Dutch; the same with
            modernised spelling; DeepL's modern Dutch of the English (when read).
  `compare` per frame: of the pairs whose English has the frame, the share whose Dutch version has it too (and back).
            historical vs modernised spelling = the spelling effect; modernised vs DeepL = vocabulary + idiom (+ the
            freedom of an 18th-c. translator: content differs more than in DeepL; shown by alignment-score band).

Run: env -u VIRTUAL_ENV uv run python scripts/taaleigen.py spelling
     env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/taaleigen.py select | read-deepl F.docx | tag --model D | compare
Output: scratch `one_tagger/taaleigen/` (spelling.{json,md}, parallel/).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

from trifecta_annotation.normalize import normalize_hist_dutch  # noqa: E402
from trifecta_annotation.tagger import read_conll, spans  # noqa: E402

RARE = {"PRESERVING": 4, "CURE": 5, "INGESTION": 8}  # column index in tagger_joint.LAYERS
K = 5

# Word-level spelling modernisation, 17th–18th c. -> modern Dutch. Applied to both sides, so a rule that also bends a
# modern word (zout -> sout) does no harm: only the match matters. Order matters.
RULES = [
    (r"ſ", "s"), (r"uy", "ui"), (r"y", "ij"), (r"ae", "aa"), (r"ph", "f"), (r"gh", "g"), (r"ck", "k"),
    (r"c(?=[aoulrt])", "k"), (r"^z", "s"), (r"(?<=[aeiou])gt", "cht"), (r"dt$", "d"), (r"sch$", "s"),
    (r"([aeou])\1(?=[^aeiouij][aeiou])", r"\1"),  # open syllable: droogen -> drogen, heeren -> heren
    (r"ue", "u"),
]


def modern(w: str) -> str:
    w = normalize_hist_dutch(w)
    for a, b in RULES:
        w = re.sub(a, b, w)
    return w


def spelling(args) -> None:
    root = Path(resolve("one_tagger"))
    out = root / "taaleigen"
    out.mkdir(parents=True, exist_ok=True)
    meta = [json.loads(x) for x in (root / "data" / "sentences.jsonl").read_text().splitlines()]
    raw, mod = Counter(), Counter()  # DeepL Dutch vocabulary as is / modernised
    si, cur = 0, []
    for line in (root / "data" / "joint.bio.tsv").read_text(encoding="utf-8").split("\n")[1:] + [""]:
        if line.strip():
            cur.append(line.split("\t")[0])
        elif cur:
            if meta[si]["source"] == "nl_deepl":
                raw.update(w.lower() for w in cur)
                mod.update(modern(w) for w in cur)
            si, cur = si + 1, []
    res: dict = defaultdict(Counter)
    examples: dict = defaultdict(list)
    for k in range(1, K + 1):
        gold = read_conll(root / "joint_cv" / "xlmr_dapt__nl" / f"fold_{k}" / "gold_nl.tsv")
        p_nl = read_conll(root / "joint_cv" / "xlmr_dapt__nl" / f"fold_{k}" / "pred_nl.tsv")
        p_j = read_conll(root / "joint_cv" / "xlmr_dapt__joint" / f"fold_{k}" / "pred_nl.tsv")
        for g, a, b in zip(gold, p_nl, p_j):
            toks = [r[0] for r in g]
            for frame, j in RARE.items():
                A, B = spans([r[1 + j] for r in a]), spans([r[1 + j] for r in b])
                for sp in spans([r[1 + j] for r in g]):
                    words = [w for w in toks[sp[0]:sp[1]] if any(c.isalpha() for c in w)]
                    if all(raw[w.lower()] for w in words):
                        cls = "in DeepL"
                    elif all(mod[modern(w)] for w in words):
                        cls = "spelling only"
                    else:
                        cls = "vocabulary/idiom"
                    res[(frame, cls)]["n"] += 1
                    res[(frame, cls)]["nl_only"] += sp in A
                    res[(frame, cls)]["joint"] += sp in B
                    if cls != "in DeepL":
                        examples[(frame, cls)].append(dict(
                            span=" ".join(toks[sp[0]:sp[1]]), label=sp[2], joint=sp in B,
                            missing=[w for w in words if not mod[modern(w)]] or [w for w in words if not raw[w.lower()]],
                            modern=[modern(w) for w in words]))
    rows = []
    L = ["# Rare Dutch frames: spelling vs vocabulary/idiom", "",
         "Recall of the Dutch gold spans (5 block folds), adapted XLM-R trained on Dutch gold only vs on all four "
         "sources.", "", "| frame | class | spans | Dutch-only recall | all-sources recall |", "|---|---|---|---|---|"]
    for frame in RARE:
        for cls in ("in DeepL", "spelling only", "vocabulary/idiom"):
            c = res[(frame, cls)]
            if not c["n"]:
                continue
            r = dict(frame=frame, cls=cls, n=c["n"], nl_only=round(c["nl_only"] / c["n"], 3),
                     joint=round(c["joint"] / c["n"], 3))
            rows.append(r)
            L.append(f"| {frame} | {cls} | {r['n']} | {r['nl_only']:.2f} | {r['joint']:.2f} |")
    for key, ex in examples.items():
        L += ["", f"## {key[0]}, {key[1]} (first 25)", ""]
        L += [f"- {e['span']} ({e['label']}{', found' if e['joint'] else ''}) → {' '.join(e['modern'])}" for e in ex[:25]]
    (out / "spelling.json").write_text(json.dumps(dict(rows=rows, examples={f"{a}|{b}": v for (a, b), v in
                                                                             examples.items()}), indent=1,
                                                  ensure_ascii=False))
    (out / "spelling.md").write_text("\n".join(L) + "\n")
    print("\n".join(L[:6 + len(rows)]))
    print(f"-> {out / 'spelling.md'}")


# ---------------------------------------------------------------- parallel texts
TOKEN = re.compile(r"\w+(?:['’]\w+)*|[^\w\s]", re.UNICODE)
WORKS = ("stedman", "buchan", "cheyne")
FRAMES = ["FOOD_ENTITY", "FOOD_ATTRIBUTES", "DESCRIPTOR", "COOKING_CREATION", "PRESERVING", "CURE", "INGREDIENTS",
          "INGESTION"]


def toks(text: str) -> list[str]:
    return TOKEN.findall(text.replace("ſ", "s"))


def modern_token(w: str) -> str:
    """modern() keeping capitalisation; punctuation unchanged."""
    if not any(c.isalpha() for c in w):
        return w
    m = modern(w) or w
    return m[:1].upper() + m[1:] if w[:1].isupper() else m


def _pdir() -> Path:
    d = Path(resolve("one_tagger")) / "taaleigen" / "parallel"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _tag(tg, token_lists: list[list[str]]) -> list[list[list[str]]]:
    n = tg.n_layers
    return tg.predict([[[t] + ["O"] * n for t in ts] for ts in token_lists])


def select(args) -> None:
    import csv

    from trifecta_annotation.tagger import Tagger
    src = Path(resolve("parallel_texts"))
    pairs = []
    for w in WORKS:
        with (src / w / "aligned.tsv").open(encoding="utf-8") as f:
            for i, r in enumerate(csv.DictReader(f, delimiter="\t")):
                if r["nl"] and float(r["score"]) >= args.min_score:
                    pairs.append(dict(work=w, row=i, score=float(r["score"]), en=r["en"], nl=r["nl"]))
    tg = Tagger.load(Path(resolve("one_tagger")) / "models" / "cv5_en" / "macberth" / "fold_1", device="cpu")
    pred = _tag(tg, [toks(p["en"]) for p in pairs])
    # the paper layout: columns 3-6 = COOKING_CREATION, PRESERVING, CURE, CURE__L1 (a frame beyond a bare food word)
    keep = [p for p, s in zip(pairs, pred) if any(t != "O" for r in s for t in r[4:8])]
    print(f"{len(pairs)} pairs >= {args.min_score}; {len(keep)} with a cooking/preserving/cure span in English "
          f"({dict(Counter(p['work'] for p in keep))})")
    from docx import Document
    doc = Document()
    d = _pdir()
    with (d / "pairs.jsonl").open("w", encoding="utf-8") as f:
        for pid, p in enumerate(keep):
            p["pid"] = pid
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
            doc.add_paragraph(f"[P{pid}] {p['en']}")
    doc.save(d / "pairs_en.docx")
    print(f"{sum(len(p['en']) for p in keep):,} characters for DeepL -> {d / 'pairs_en.docx'}")


def read_deepl(args) -> None:
    from docx import Document
    d = _pdir()
    pairs = [json.loads(x) for x in (d / "pairs.jsonl").read_text().splitlines()]
    got = {}
    key = re.compile(r"^\s*\[P(\d+)\]\s*")
    for path in args.translated:
        for par in Document(path).paragraphs:
            m = key.match(par.text)
            if m:
                got[int(m.group(1))] = par.text[m.end():].strip()
    for p in pairs:
        if p["pid"] in got:
            p["deepl"] = got[p["pid"]]
    (d / "pairs.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in pairs))
    print(f"DeepL text for {len(got)} of {len(pairs)} pairs")


def tag(args) -> None:
    from trifecta_annotation.tagger import Tagger
    d = _pdir()
    pairs = [json.loads(x) for x in (d / "pairs.jsonl").read_text().splitlines()]
    tg = Tagger.load(Path(args.model), device=args.device)
    names = json.loads((Path(args.model) / "tagger.json").read_text()).get("layer_names")
    versions = {"en": [toks(p["en"]) for p in pairs], "nl_hist": [toks(p["nl"]) for p in pairs]}
    versions["nl_modern"] = [[modern_token(t) for t in ts] for ts in versions["nl_hist"]]
    if all("deepl" in p for p in pairs):
        versions["nl_deepl"] = [toks(p["deepl"]) for p in pairs]
    out = {}
    for v, tl in versions.items():
        pred = _tag(tg, tl)
        out[v] = [[r[1:] for r in s] for s in pred]
        print(f"tagged {v}: {len(tl)}", flush=True)
    (d / "tags.json").write_text(json.dumps(dict(model=args.model, layer_names=names, tokens=versions, tags=out)))
    print(f"-> {d / 'tags.json'}")


def compare(args) -> None:
    d = _pdir()
    pairs = [json.loads(x) for x in (d / "pairs.jsonl").read_text().splitlines()]
    t = json.loads((d / "tags.json").read_text())
    names = t["layer_names"] or ["FOOD_ENTITY", "FOOD_ATTRIBUTES", "DESCRIPTOR", "COOKING_CREATION", "PRESERVING",
                                 "CURE", "CURE__L1", "INGREDIENTS", "INGESTION"]

    def has(tags: list[list[str]]) -> set[str]:
        return {names[j] for row in tags for j, x in enumerate(row) if x != "O" and names[j] in FRAMES}

    sets = {v: [has(s) for s in tags] for v, tags in t["tags"].items()}
    nl_versions = [v for v in ("nl_hist", "nl_modern", "nl_deepl") if v in sets]
    bands = [("all", 0.0, 2.0), ("score 0.70-0.80", 0.0, 0.8), ("score >= 0.80", 0.8, 2.0)]
    L = ["# Frames across the parallel texts: does the Dutch version carry the English frame?", "",
         "Share of pairs whose English side has the frame (tagger) in which the Dutch version has it too; "
         "n = pairs with the frame in English.", ""]
    rows = []
    for work in ("all", *WORKS):
        for band, lo, hi in bands:
            ix = [i for i, p in enumerate(pairs) if (work == "all" or p["work"] == work) and lo <= p["score"] < hi]
            if not ix:
                continue
            L += [f"## {work}, {band} ({len(ix)} pairs)", "", "| frame | n | " + " | ".join(nl_versions) +
                  " | reverse: EN has it, given " + nl_versions[0] + " |", "|---|---|" + "---|" * (len(nl_versions) + 1)]
            for fr in FRAMES:
                en = [i for i in ix if fr in sets["en"][i]]
                if not en:
                    continue
                cells = [sum(fr in sets[v][i] for i in en) / len(en) for v in nl_versions]
                nlh = [i for i in ix if fr in sets[nl_versions[0]][i]]
                rev = sum(fr in sets["en"][i] for i in nlh) / len(nlh) if nlh else float("nan")
                L.append(f"| {fr} | {len(en)} | " + " | ".join(f"{c:.2f}" for c in cells) + f" | {rev:.2f} |")
                rows.append(dict(work=work, band=band, frame=fr, n=len(en), **dict(zip(nl_versions, cells)),
                                 reverse=rev))
            L.append("")
    (d / "compare.md").write_text("\n".join(L) + "\n")
    (d / "compare.json").write_text(json.dumps(rows, indent=1))
    print("\n".join(L))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("spelling")
    s = sub.add_parser("select")
    s.add_argument("--min-score", type=float, default=0.7)
    r = sub.add_parser("read-deepl")
    r.add_argument("translated", type=Path, nargs="+")
    t = sub.add_parser("tag")
    t.add_argument("--model", required=True, help="a saved tagger dir (tagger_joint.py --final)")
    t.add_argument("--device")
    sub.add_parser("compare")
    args = ap.parse_args()
    {"spelling": spelling, "select": select, "read-deepl": read_deepl, "tag": tag, "compare": compare}[args.cmd](args)


if __name__ == "__main__":
    main()
