"""Translate-train via DeepL document translation (plans/steps/ONE_TAGGER.md; Rik, 6 Dec: "docx route").

`make`: annotated English BIO sentences -> a .docx in which every span has its own font colour (unique within the
sentence). Spans that overlap (FOOD_LU inside a Food_Material, nested CURE) cannot share a run, so a sentence is
written in as many copies as needed, each copy holding a set of non-overlapping spans. Each paragraph starts with a
grey "[S<sentence>-<copy>]" key. A key file (json) records colour -> column/label.
`read`: the DeepL-translated .docx -> Dutch tokens + spans -> layered BIO (paper layout + INGREDIENTS + INGESTION;
"-" where the source never annotated a column). Copy 1's Dutch is the text; spans from other copies are carried over by
matching the copy's words to copy 1's (DeepL words copies slightly differently). Stats: spans carried over / lost per column.

Output is bronze (modern Dutch, machine-translated): training only, never test.
Run: env -u VIRTUAL_ENV uv run python scripts/deepl_bio_docx.py make --name pilot --n 40
     env -u VIRTUAL_ENV uv run python scripts/deepl_bio_docx.py read --name full --translated <part1.docx> <part2.docx> ...
     (full set: make --name full --parts 3)
"""
from __future__ import annotations

import argparse
import difflib
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

from docx import Document
from docx.shared import RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

from trifecta_annotation.adapters.inception_bio import EXTENDED_COLUMNS, UNANNOTATED, BioSentence, to_rows  # noqa: E402
from trifecta_annotation.tagger import spans as bio_spans  # noqa: E402

GREY = RGBColor(0x80, 0x80, 0x80)
KEY = re.compile(r"^\s*\[S(\d+)-(\d+)\]\s*")
NO_SPACE_BEFORE = {".", ",", ";", ":", "!", "?", ")", "]", "'s"}


def read_bio(path: Path) -> tuple[list[str], list[tuple[list[str], set]]]:
    """Layered BIO with header -> (columns, [(tokens, spans)])."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    cols = lines[0].split("\t")[1:]
    out, cur = [], []
    for line in lines[1:] + [""]:
        if line.strip():
            cur.append(line.split("\t"))
            continue
        if cur:
            toks = [r[0] for r in cur]
            sp = set()
            for j, col in enumerate(cols):
                cells = [r[1 + j].split("|") for r in cur]
                for lv in range(max(len(c) for c in cells)):
                    for a, b, lab in bio_spans([c[lv] if lv < len(c) else "O" for c in cells]):
                        sp.add((a, b, col, lab))
            out.append((toks, sp))
            cur = []
    return cols, out


def groups(spans: set) -> list[list[tuple]]:
    """Partition spans into sets without overlap (greedy, longest first)."""
    out: list[list[tuple]] = []
    for sp in sorted(spans, key=lambda x: (-(x[1] - x[0]), x[0], x[2])):
        for g in out:
            if all(o[1] <= sp[0] or sp[1] <= o[0] for o in g):
                g.append(sp)
                break
        else:
            out.append([sp])
    return out or [[]]


def colour(k: int) -> RGBColor:
    """Distinct, clearly non-black, non-grey colours; unique for k < 200."""
    return RGBColor(40 + (k * 67) % 200, 40 + (k * 131) % 200, 40 + (k * 29 + 100) % 200)


def make(args) -> None:
    out = Path(resolve("deepl_bio"))
    out.mkdir(parents=True, exist_ok=True)
    sources = [("gold_final", Path.home() / "develop/extracting-food-uses/data/english/gold_final.tsv"),
               ("en_bronze", Path(resolve("bio_inception")) / "en" / "vote2.tsv")]
    items = []
    for name, path in sources:
        cols, sents = read_bio(path)
        items += [dict(source=name, columns=cols, tokens=t, spans=sorted(s)) for t, s in sents if t]
    if args.n:
        random.seed(42)
        items = random.sample([i for i in items if len(i["spans"]) >= 3], args.n)
    key = []
    parts = max(1, args.parts)
    size = -(-len(items) // parts)
    docs = [Document() for _ in range(parts)]
    for sid, it in enumerate(items):
        doc = docs[sid // size]
        copies = groups(set(map(tuple, it["spans"])))
        entry = dict(sid=sid, source=it["source"], columns=it["columns"], tokens=it["tokens"], copies=[])
        for c, g in enumerate(copies, 1):
            owner = {}
            for k, sp in enumerate(sorted(g)):
                for i in range(sp[0], sp[1]):
                    owner[i] = k
            p = doc.add_paragraph()
            r = p.add_run(f"[S{sid}-{c}] ")
            r.font.color.rgb = GREY
            i, toks = 0, it["tokens"]
            while i < len(toks):
                k = owner.get(i)
                j = i
                while j + 1 < len(toks) and owner.get(j + 1) == k:
                    j += 1
                text = ""
                for t in range(i, j + 1):
                    sep = "" if (t == 0 or toks[t] in NO_SPACE_BEFORE) else " "
                    text += sep + toks[t]
                run = p.add_run(text)
                if k is not None:
                    run.font.color.rgb = colour(k)
                i = j + 1
            entry["copies"].append([dict(colour=str(colour(k)), start=sp[0], end=sp[1], column=sp[2], label=sp[3])
                                    for k, sp in enumerate(sorted(g))])
        key.append(entry)
    for k, d in enumerate(docs, 1):
        d.save(out / (f"{args.name}_en.docx" if parts == 1 else f"{args.name}_part{k}_en.docx"))
    (out / f"{args.name}_key.json").write_text(json.dumps(key, ensure_ascii=False))
    n_par = sum(len(e["copies"]) for e in key)
    chars = sum(len(" ".join(e["tokens"])) * len(e["copies"]) for e in key)
    print(f"{len(key)} sentences, {n_par} paragraphs (copies), ~{chars:,} characters, {parts} file(s) in {out}")


TOKEN = re.compile(r"\w+(?:['’]\w+)*|[^\w\s]", re.UNICODE)  # hyphen splits: "_kentish_-kersen" -> kentish, kersen
# DeepL pulls a Dutch function word into a coloured span ("er eieren", "van voedsel"); trimmed when the English span
# did not itself start with an article or preposition.
NL_LEAD = {"er", "van", "de", "het", "den", "der", "des", "een", "'s"}
EN_LEAD = {"the", "a", "an", "of", "in", "to", "some"}


def read(args) -> None:
    out = Path(resolve("deepl_bio"))
    key = {e["sid"]: e for e in json.loads((out / f"{args.name}_key.json").read_text())}
    got: dict[int, dict[int, tuple[str, dict[str, tuple[int, int]]]]] = {}
    for p in (p for t in args.translated for p in Document(t).paragraphs):
        text, spans = "", {}
        for run in p.runs:
            col = str(run.font.color.rgb) if run.font.color is not None and run.font.color.rgb is not None else None
            a = len(text)
            text += run.text
            if col and col != str(GREY):
                lo, hi = spans.get(col, (a, len(text)))
                spans[col] = (min(lo, a), max(hi, len(text)))
        m = KEY.match(text)
        if not m:
            continue
        cut = m.end()
        body = text[cut:]
        spans = {c: (max(0, a - cut), b - cut) for c, (a, b) in spans.items() if b > cut}
        got.setdefault(int(m.group(1)), {})[int(m.group(2))] = (body, spans)
    st = Counter()
    sents = []
    for sid, e in key.items():
        if sid not in got or 1 not in got[sid]:
            st["sentence missing"] += 1
            continue
        base = got[sid][1][0]
        toks = [(m.group(), m.start(), m.end()) for m in TOKEN.finditer(base)]
        spans = set()
        for c, spec in enumerate(e["copies"], 1):
            if c not in got[sid]:
                st["copy missing"] += len(spec)
                continue
            body, cs = got[sid][c]
            ctoks = [(m.group(), m.start(), m.end()) for m in TOKEN.finditer(body)]
            # DeepL words a copy slightly differently (Als/Nadat, een/één, u/je): map the copy's tokens onto copy 1's
            sm = difflib.SequenceMatcher(a=[t[0].lower() for t in ctoks], b=[t[0].lower() for t in toks], autojunk=False)
            to_base = {}
            for blk in sm.get_matching_blocks():
                for k in range(blk.size):
                    to_base[blk.a + k] = blk.b + k
            same = [t[0] for t in ctoks] == [t[0] for t in toks]
            for sp in spec:
                if sp["colour"] not in cs:
                    st[f"lost/{sp['column']}"] += 1
                    continue
                a, b = cs[sp["colour"]]
                ix = [i for i, (_, ta, tb) in enumerate(ctoks) if ta < b and a < tb]
                mapped = [to_base[i] for i in ix if i in to_base]
                # keep when every word maps, or the ends map and the mapped stretch is no longer than the original
                if not ix or not mapped or (len(mapped) < len(ix) and not (ix[0] in to_base and ix[-1] in to_base)):
                    st[f"lost (copy worded differently)/{sp['column']}"] += 1
                    continue
                lo, hi = min(mapped), max(mapped) + 1
                en_first = e["tokens"][sp["start"]].lower()
                while hi - lo > 1 and toks[lo][0].lower() in NL_LEAD and en_first not in EN_LEAD:
                    lo += 1
                    st["leading function word trimmed"] += 1
                if hi - lo > len(ix) + 2:
                    st[f"lost (copy worded differently)/{sp['column']}"] += 1
                    continue
                spans.add((lo, hi, sp["column"], sp["label"]))
                st[f"kept/{sp['column']}"] += 1
                if c > 1 and not same:
                    st["kept via word matching"] += 1
        bs = BioSentence(e["source"], sid, [t for t, _, _ in toks], spans, "deepl")
        sents.append((bs, e["columns"]))
    path = out / f"{args.name}_nl.bio.tsv"
    with path.open("w", encoding="utf-8") as f:  # columns the source never annotated -> "-" (masked in training)
        f.write("\t".join(["token", *EXTENDED_COLUMNS]) + "\n\n")
        for bs, cols in sents:
            for row in to_rows(bs, EXTENDED_COLUMNS):
                f.write("\t".join([row[0]] + [v if c in cols else UNANNOTATED
                                               for c, v in zip(EXTENDED_COLUMNS, row[1:])]) + "\n")
            f.write("\n")
    kept = sum(v for k2, v in st.items() if k2.startswith("kept/"))
    total = kept + sum(v for k2, v in st.items() if k2.startswith(("lost", "copy missing")))
    print(f"{len(sents)} sentences; spans kept {kept}/{total} ({kept / max(1, total):.0%})")
    for k2, v in sorted(st.items()):
        print(f"  {k2}: {v}")
    (out / f"{args.name}_read_stats.json").write_text(json.dumps(st, indent=1))
    # which key sentences came back, in file order (build_joint_bio.py pairs them with their metadata)
    (out / f"{args.name}_returned_sids.json").write_text(json.dumps([bs.sentence_id for bs, _ in sents]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--name", required=True)
    m.add_argument("--n", type=int, help="random sample of n sentences (pilot)")
    m.add_argument("--parts", type=int, default=1, help="split into this many .docx files")
    r = sub.add_parser("read")
    r.add_argument("--name", required=True)
    r.add_argument("--translated", required=True, type=Path, nargs="+", help="the translated file(s)")
    args = ap.parse_args()
    make(args) if args.cmd == "make" else read(args)


if __name__ == "__main__":
    main()
