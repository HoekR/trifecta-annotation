"""Align the annotated English Buchan excerpt (INCEpTION export, *Domestic Medicine* 1791) with the Dutch translation
*Huislyke geneeskunde* (Utrecht 1780, Google Books PDF, Rik 6 Dec) — plans/steps/TWO_SIDED_VOCAB.md § Parallel texts.

The Dutch is a whole book from an earlier, shorter English edition; the English is an annotated excerpt. So: (1) locate:
every English sentence's nearest Dutch sentence by LaBSE; confident matches (anchors) cut the English into sections,
each mapped to the Dutch range of its anchors plus a margin; (2) align each section inside its window (same DP as Stedman). Output keeps the INCEpTION
sentence id per English side, so the annotations can be projected later.
Also Cheyne (--work cheyne): Dutch *Eene proeve om gezond en lang te leeven* (1727, Google Books PDF, Rik 6 Dec);
English = the event model output for book44 (MacBERTh-labelled food sentences, 1,113; silver, not gold).
Output: scratch `parallel_texts/<work>/aligned.tsv`, stats.json.
Run: env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/parallel_buchan.py [--work cheyne]
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_io import resolve  # noqa: E402
from parallel_stedman import Labse, align  # noqa: E402

from trifecta_annotation.adapters.inception_tsv import parse_webanno_tsv  # noqa: E402

EN_DOC = "inception_en/export_20261014/annotation/1791_ms_Domesticmedicine.txt/Gauri_B.tsv"
ANCHOR = 0.75  # an English sentence whose best Dutch match reaches this is an anchor (median best match is ~0.57: noise)
SECTION_GAP = 150  # two anchors bracket a sentence only if their Dutch hits run forwards and lie this close
ACCEPT = 0.55  # a sentence matched between anchors is kept from this similarity on


def dutch_sentences(text: str) -> list[str]:
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # line-break hyphens
    text = text.replace("ſ", "s")
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
    out = []
    for p in paras:
        if len(p) < 20:  # page numbers, running heads
            continue
        out.extend(s.strip() for s in re.split(r"(?<=[.!?;])\s+(?=[A-Z])", p) if len(s.strip()) > 15)
    return out


WORKS = {"buchan": "buchan_nl_1780.txt", "cheyne": "cheyne_nl_1727.txt"}


def english(work: str) -> list[tuple[str, str]]:
    if work == "buchan":
        src = Path(resolve("bio_inception")).parent
        return [(str(s.sentence_id), s.text.replace("\n", " ")) for s in parse_webanno_tsv(src / EN_DOC)]
    import zipfile

    import pandas as pd  # event model output: one row per food sentence, in book order
    z = Path.home() / "develop/Trifecta-event/food_explorer/df_food_clean_lemm.tsv.zip"
    with zipfile.ZipFile(z) as zf, zf.open("df_food_clean_lemm.tsv") as f:  # the zip also holds a __MACOSX entry
        df = pd.read_csv(f, sep="\t", usecols=["Book", "Sentence"], dtype=str)
    df = df[df.Book.str.startswith("book44")].drop_duplicates("Sentence")
    return [(str(i), t) for i, t in zip(df.index, df.Sentence)]


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", choices=sorted(WORKS), default="buchan")
    work = ap.parse_args().work
    d = Path(resolve("parallel_texts")) / work
    en = english(work)
    nl = dutch_sentences((d / WORKS[work]).read_text(encoding="utf-8"))
    print(f"English {len(en)} sentences, Dutch {len(nl)} sentences", flush=True)
    labse = Labse()
    E, N = labse([t for _, t in en]), labse(nl)
    sim = E @ N.T
    hit, best = sim.argmax(1), sim.max(1)
    # Anchors: confident matches. Every English sentence is matched only inside the Dutch stretch between its nearest
    # anchors before and after (when those two run forwards, < SECTION_GAP apart); accepted at >= ACCEPT.
    anchors = [i for i in range(len(en)) if best[i] >= ANCHOR]
    rows, n_bracketed = [], 0
    for i in range(len(en)):
        prev = max((a for a in anchors if a <= i), default=None)
        nxt = min((a for a in anchors if a >= i), default=None)
        j, s, how = None, 0.0, "none"
        if best[i] >= ANCHOR:
            j, s, how = int(hit[i]), float(best[i]), "anchor"
        elif prev is not None and nxt is not None and 0 <= hit[nxt] - hit[prev] <= SECTION_GAP:
            n_bracketed += 1
            lo, hi = int(hit[prev]), int(hit[nxt]) + 1
            k = int(np.argmax(sim[i, lo:hi]))
            if sim[i, lo + k] >= ACCEPT:
                j, s, how = lo + k, float(sim[i, lo + k]), "bracketed"
        rows.append(dict(en_sentence_id=en[i][0], how=how, score=round(s, 3), en=en[i][1],
                         nl=nl[j] if j is not None else ""))
    info = dict(anchors=len(anchors), bracketed=n_bracketed)
    with (d / "aligned.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["en_sentence_id", "how", "score", "en", "nl"], delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    pairs = [r for r in rows if r["nl"]]
    stats = dict(en_sentences=len(en), nl_sentences=len(nl), **info, pairs=len(pairs),
                 pairs_score_ge_0_6=sum(r["score"] >= 0.6 for r in pairs),
                 en_unmatched=sum(1 for r in rows if not r["nl"]))
    (d / "stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
