"""Corpus for continued MLM pretraining of XLM-R on historical Dutch + English (plans/steps/ONE_TAGGER.md, step 2).

Rik, 6 Dec: "go ahead, exclude the cascade gold sources". Excluded: every source document of the cascade gold
(`trifecta_gold_csv`: the 61 DBNL works, the Dutch and English INCEpTION documents, preservare), matched by DBNL id
and, for English Gutenberg works, by title keywords (EN_EXCLUDE; printed for review).

Dutch: colonial OCR, Dutch Gutenberg, the Buchan / Cheyne translations (whole), and DBNL XML non-fiction + prose
(general historical Dutch; poetry, drama and children's books left out), sampled to the budget.
English: Project Gutenberg, authors born <= 1870: all cookery / home economics (TX), the 77 event works where found,
then medicine and travel (Asia / Pacific first) up to the budget.

Quality filter per paragraph (OCR garbage out, other languages out), ~1% of each source's tokens held out as
whole documents (at least one per source), so the held-out MLM loss is not on neighbouring text. Output: scratch `dapt_corpus/{nl,en}/{train,heldout}.txt` (one
paragraph per line) + docs.csv.

Run: env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/dapt_corpus.py select-en   # list, exclusions
     env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/dapt_corpus.py fetch-en    # polite, 2 s/request
     env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/dapt_corpus.py build [--budget-mtok 25]
"""
from __future__ import annotations

import argparse
import html
import random
import re
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

UA = {"User-Agent": "trifecta-annotation research fetch (polite, 1 req/2s)"}
# English cascade-gold sources (INCEpTION EN documents), as Gutenberg title/author keywords
EN_EXCLUDE = ["eales", "pegu", "english housewifry", "domestic medicine", "maternal management",
              "interior districts of africa", "housekeeper's instructor", "experienced english housekeeper",
              "leslie, eliza", "woman's journey round the world", "eight years", "creole", "science in the kitchen",
              "paper-bag cookery", "former philippines", "canning", "central borneo", "preservation of food",
              "food for the sick", "adulteration", "food remedies"]
# English per-kind caps (millions of train tokens): without them cookery fills the budget before medicine and travel
EN_CAPS = {"gutenberg_en/cookery": 8.0, "gutenberg_en/medicine": 5.0, "gutenberg_en/travel": 3.0}
DBNL_KEEP = {"non-fictie", "proza", "sec - letterkunde", "sec - taalkunde"}
DBNL_DROP_GGC = ("kinderboek", "prentenboek", "jeugd", "gedicht", "liederen", "dichtkunst", "rijmvertelling")


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def out_dir() -> Path:
    d = Path(resolve("dapt_corpus"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def born(a: str) -> int | None:
    m = re.search(r", (\d{3,4})\??-", str(a))
    return int(m.group(1)) if m else None


def select_en(args) -> None:
    cat = pd.read_csv(Path(resolve("gutenberg_nl")) / "pg_catalog.csv")
    en = cat[(cat.Language == "en") & (cat.Type == "Text")].copy()
    en["born"] = en.Authors.map(born)
    en = en[en.born.fillna(9999) <= 1870]
    loc, subj = en.LoCC.fillna(""), en.Subjects.fillna("")
    title_auth = (en.Title.fillna("") + " | " + en.Authors.fillna("")).str.lower()
    events = pd.read_csv(resolve("event_en_works"), sep=None, engine="python")
    ev_keys = [re.sub(r"[^a-z ]", "", str(t).lower())[:28].strip() for t in events.title]
    en["event"] = [any(k and k in re.sub(r"[^a-z ]", "", t) for k in ev_keys) for t in title_auth]
    en["kind"] = None
    en.loc[loc.str.match(r"^(RM|RS|RA|RC|RG|RJ|RV)") | subj.str.contains("Medicine, Popular|Diet", case=False), "kind"] = "medicine"
    en.loc[loc.str.match(r"^(G|DS|DT|DU|F1|F2)") & subj.str.contains("Description and travel", case=False), "kind"] = "travel"
    en.loc[loc.str.startswith("TX") | subj.str.contains("Cookery|Home economics", case=False), "kind"] = "cookery"
    en.loc[en.event, "kind"] = "event"
    en = en[en.kind.notna()].copy()
    en["excluded"] = [next((k for k in EN_EXCLUDE if k in t), "") for t in title_auth[en.index]]
    en["prio"] = en.kind.map({"event": 0, "cookery": 1, "medicine": 2, "travel": 3})
    en["asia"] = en.LoCC.fillna("").str.match(r"^(DS|DU)")
    en = en.sort_values(["prio", "asia"], ascending=[True, False])
    en[["Text#", "kind", "event", "excluded", "born", "LoCC", "Title", "Authors"]].to_csv(out_dir() / "en_selection.csv", index=False)
    print(en.kind.value_counts().to_dict(), "| excluded:", int((en.excluded != "").sum()))
    for _, r in en[en.excluded != ""].iterrows():
        print(f"  excluded [{r.excluded}] #{r['Text#']} {str(r.Title)[:70]!r}")


def fetch_en(args) -> None:
    d = out_dir() / "gutenberg_en"
    d.mkdir(exist_ok=True)
    sel = pd.read_csv(out_dir() / "en_selection.csv")
    sel = sel[sel.excluded.isna()].head(args.max_books)
    t0, done = time.time(), 0
    for i, n in enumerate(sel["Text#"], 1):
        p = d / f"pg{n}.txt"
        if not (p.exists() and p.stat().st_size > 0):
            try:
                with urllib.request.urlopen(urllib.request.Request(
                        f"https://www.gutenberg.org/cache/epub/{n}/pg{n}.txt", headers=UA), timeout=60) as r:
                    p.write_bytes(r.read())
                done += 1
            except Exception as e:  # noqa: BLE001
                print(f"  failed #{n}: {e}", flush=True)
            time.sleep(2)
        if i % 25 == 0 or i == len(sel):
            log(f"{i}/{len(sel)} books, {done} fetched, {time.time() - t0:.0f}s")


# ---------------------------------------------------------------- text extraction

def gutenberg_body(text: str) -> str:
    s = text.find("*** START OF")
    e = text.find("*** END OF")
    s = text.find("\n", s) + 1 if s >= 0 else 0
    return text[s:e if e > 0 else len(text)]


def paragraphs(text: str) -> list[str]:
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    return [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)]


def tei_paragraphs(xml: str) -> list[str]:
    body = xml[xml.find("<body"):] if "<body" in xml else xml
    body = re.sub(r"<note\b.*?</note>", " ", body, flags=re.S)  # footnotes, editorial notes
    parts = re.split(r"</(?:p|l|head|item|lg)>", body)
    return [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", p))).strip() for p in parts]


WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
# Function words, historical spellings included: a paragraph must be in the side's language (the colonial OCR holds
# Latin appendices, which pass every other check).
FUNC = {"nl": set("de het een en van in is dat die te zijn met op voor niet aan er als ook maar zo zoo of door hij zy "
                  "zij men wordt word deze deeze dit by bij uit naar tot den der des".split()),
        "en": set("the and of to in is that it with for as be by on not this which are or from at his was have an "
                  "they but their".split())}


def good(p: str, lang: str) -> bool:
    """Keep running text in `lang`; drop OCR garbage, tables, lists of numbers, running heads, other languages."""
    if len(p) < 80:
        return False
    toks = p.split()
    low = [t.strip(".,;:!?()'\"[]").lower() for t in toks]
    own = sum(t in FUNC[lang] for t in low) / max(1, len(low))
    other = sum(t in FUNC["en" if lang == "nl" else "nl"] for t in low) / max(1, len(low))
    if own < 0.12 or other >= own:  # "of", "in" are both Dutch and English: the other side must score lower
        return False
    words = [t for t in toks if WORD.fullmatch(t.strip(".,;:!?()'\"[]«»"))]
    if len(words) / max(1, len(toks)) < 0.7:
        return False
    avg = sum(map(len, words)) / max(1, len(words))
    return 3.0 <= avg <= 9.0


def gold_dbnl_ids() -> set[str]:
    g = pd.read_csv(resolve("trifecta_gold_csv"), usecols=["corpus", "source_path"])
    return {Path(p).name for p in g.source_path.dropna().astype(str) if p.endswith(".xml")}


def dutch_docs(rng: random.Random):
    """(source, doc_id, paragraphs) for every Dutch document, domain sources first."""
    for f in sorted(Path(resolve("colonial_books_ocr")).rglob("*.txt")):
        yield "colonial_ocr", f.stem, paragraphs(f.read_text(encoding="utf-8", errors="ignore"))
    for f in sorted(Path(resolve("gutenberg_nl")).glob("pg*.txt")):
        yield "gutenberg_nl", f.stem, paragraphs(gutenberg_body(f.read_text(encoding="utf-8", errors="ignore")))
    for w in ("buchan", "cheyne"):
        for f in (Path(resolve("parallel_texts")) / w).glob("*_nl_*.txt"):
            yield "parallel_nl", f.stem, paragraphs(f.read_text(encoding="utf-8", errors="ignore"))
    meta = pd.read_json(resolve("dbnl_work_genre"), lines=True)
    meta = meta[meta.has_xml == True]  # noqa: E712
    keep = set()
    for wid, ga in zip(meta.work_id, meta.genre_assertions):
        vals = [str(a.get("value", "")).lower() for a in ga or []]
        if any(v in DBNL_KEEP for v in vals) and not any(k in v for v in vals for k in DBNL_DROP_GGC):
            keep.add(str(wid))
    excl = gold_dbnl_ids()
    with zipfile.ZipFile(resolve("dbnl_xml")) as z:
        names = [n for n in z.namelist() if n.endswith(".xml")]
        rng.shuffle(names)  # DBNL is sampled to the budget: random order, not alphabetical
        for n in names:
            stem = Path(n).name
            if stem in excl:
                yield "excluded_gold", stem, []
                continue
            if not any(stem.startswith(k) or k in stem for k in keep):
                continue
            yield "dbnl", stem, tei_paragraphs(z.read(n).decode("utf-8", errors="ignore"))


def english_docs():
    sel = pd.read_csv(out_dir() / "en_selection.csv")
    sel = sel[sel.excluded.isna()]
    d = out_dir() / "gutenberg_en"
    for n, kind in zip(sel["Text#"], sel.kind):
        p = d / f"pg{n}.txt"
        if p.exists():
            yield f"gutenberg_en/{kind}", p.stem, paragraphs(gutenberg_body(p.read_text(encoding="utf-8", errors="ignore")))


def build(args) -> None:
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained("xlm-roberta-base")
    rng = random.Random(42)
    budget = int(args.budget_mtok * 1e6)
    rows = []
    sources = {"nl": lambda: dutch_docs(rng), "en": english_docs}
    for lang in args.lang:
        docs = sources[lang]()
        d = out_dir() / lang
        d.mkdir(exist_ok=True)
        n_tok, t0, src_tok, src_ho = 0, time.time(), {}, {}
        with (d / "train.txt").open("w", encoding="utf-8") as tr, (d / "heldout.txt").open("w", encoding="utf-8") as ho:
            for k, (src, did, paras) in enumerate(docs):
                if src == "excluded_gold":
                    rows.append(dict(lang=lang, source=src, doc=did, paragraphs=0, tokens=0, split="excluded"))
                    continue
                if n_tok >= budget:
                    break
                if src in EN_CAPS and src_tok.get(src, 0) >= EN_CAPS[src] * 1e6:
                    continue
                kept = [p for p in paras if good(p, lang)]
                if not kept:
                    continue
                ntok = sum(len(x) for x in tok(kept, add_special_tokens=False)["input_ids"])
                # held-out: ~1% of each source's tokens, whole documents, at least one per source
                seen = src_tok.get(src, 0) + ntok
                split = "heldout" if src_ho.get(src, 0) < 0.01 * seen else "train"
                src_tok[src] = seen
                if split == "heldout":
                    src_ho[src] = src_ho.get(src, 0) + ntok
                (ho if split == "heldout" else tr).write("\n".join(kept) + "\n")
                if split == "train":
                    n_tok += ntok
                rows.append(dict(lang=lang, source=src, doc=did, paragraphs=len(kept), tokens=ntok, split=split))
                if k % 100 == 0:
                    log(f"{lang}: {k} docs, {n_tok / 1e6:.1f}M train tokens ({time.time() - t0:.0f}s)")
        log(f"{lang}: done, {n_tok / 1e6:.1f}M train tokens")
    df = pd.DataFrame(rows)
    path = out_dir() / "docs.csv"
    if path.exists():  # one language at a time: keep the other language's rows
        old = pd.read_csv(path)
        df = pd.concat([old[~old.lang.isin(args.lang)], df])
    df.to_csv(path, index=False)
    print(df.groupby(["lang", "split", "source"]).agg(docs=("doc", "count"), tokens=("tokens", "sum")).to_string())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("select-en")
    f = sub.add_parser("fetch-en")
    f.add_argument("--max-books", type=int, default=400)
    b = sub.add_parser("build")
    b.add_argument("--budget-mtok", type=float, default=25.0, help="train tokens per language, millions")
    b.add_argument("--lang", nargs="+", default=["nl", "en"], choices=["nl", "en"])
    args = ap.parse_args()
    {"select-en": select_en, "fetch-en": fetch_en, "build": build}[args.cmd](args)


if __name__ == "__main__":
    main()
