"""INCEpTION exports -> layered BIO for the one-tagger experiment (plans/steps/ONE_TAGGER.md, step 1).

Dutch (`inception_nl`, export 3 Jul 2026): per document only the annotators with real work (>= --min-labels labels)
count; a span is gold when a majority of them (at least 2) marked it identically. Also written: each annotator's own
version (for the agreement figures and for later choices), and per-column pairwise agreement = the noise floor.
English (`inception_en`, export 14 Oct 2026): extra data next to the paper's gold. Sentences that occur in
`gold_final.tsv` are left out (they sit in the paper's test folds); the rest per annotator and as a 2-vote.

Layout: the paper's columns + INGREDIENTS + INGESTION (adapters/inception_bio.py). Output: scratch `bio_inception`
(nl/, en/), with stats.json and stats.md for Rik's gate.
Run: env -u VIRTUAL_ENV uv run python scripts/inception_to_bio.py
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

from trifecta_annotation.adapters.inception_bio import (  # noqa: E402
    EXTENDED_COLUMNS, PAPER_COLUMNS, BioSentence, label_map, pairwise_agreement, read_spans, union_resolved, vote, write_bio,
)

NL_EXPORT = "inception_nl/export_20260703/annotation"
# The Dutch project's practice text is English (6 Dec): not Dutch data. It goes with the English extra data.
NL_EXPORT_ENGLISH_DOCS = {"Example (1).txt"}
EN_EXPORT = "inception_en/export_20261014/annotation"


def load(root: Path, lmap, dropped: Counter, unknown: Counter) -> dict[str, dict[str, list[BioSentence]]]:
    docs: dict[str, dict[str, list[BioSentence]]] = defaultdict(dict)
    for f in sorted(root.glob("*/*.tsv")):
        if f.stem != "INITIAL_CAS":
            docs[f.parent.name][f.stem] = read_spans(f, f.parent.name, lmap, dropped, unknown)
    return docs


def gold_final_sentences() -> set[tuple[str, ...]]:
    path = Path.home() / "develop/extracting-food-uses/data/english/gold_final.tsv"
    out, cur = set(), []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if i == 0:
            continue
        if not line.strip():
            if cur:
                out.add(tuple(cur))
            cur = []
            continue
        cur.append(line.split("\t")[0])
    if cur:
        out.add(tuple(cur))
    return out


def span_counts(sents: list[BioSentence]) -> dict:
    c = Counter((sp[2], sp[3]) for s in sents for sp in s.spans)
    by_col = Counter()
    for (col, _), n in c.items():
        by_col[col] += n
    return dict(sentences=len(sents), tokens=sum(len(s.tokens) for s in sents),
                spans_per_column={col: by_col.get(col, 0) for col in EXTENDED_COLUMNS},
                spans_per_label={f"{col}/{lab}": n for (col, lab), n in sorted(c.items())})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--min-labels", type=int, default=100, help="an annotator counts for a document from this many labels")
    args = ap.parse_args()
    scratch = Path(resolve("bio_inception"))
    src = scratch.parent
    lmap = label_map(extended=True)
    stats: dict = {"columns": EXTENDED_COLUMNS, "min_labels": args.min_labels}

    # ---- Dutch
    dropped, unknown = Counter(), Counter()
    docs = load(src / NL_EXPORT, lmap, dropped, unknown)
    nl_english = {d: docs.pop(d) for d in NL_EXPORT_ENGLISH_DOCS if d in docs}
    out = scratch / "nl"
    (out / "annotators").mkdir(parents=True, exist_ok=True)
    gold, union, per_ann, doc_rows, agreement = [], [], defaultdict(list), [], {}
    for doc, versions in docs.items():
        active = {a: v for a, v in versions.items() if sum(len(s.spans) for s in v) >= args.min_labels}
        n = len(active)
        need = max(2, math.ceil(n / 2))
        lens = {len(v) for v in active.values()}
        assert len(lens) <= 1, f"{doc}: annotators differ in sentence count {lens}"
        print(f"NL {doc}: {n} active annotators {sorted(active)}, span kept at >= {need} votes", flush=True)
        if n < 2:
            continue
        agreement[doc] = pairwise_agreement(active, EXTENDED_COLUMNS)
        for i in range(len(next(iter(active.values())))):
            v = vote([active[a][i] for a in sorted(active)], need)
            gold.append(v)
            union.append(union_resolved([active[a][i] for a in sorted(active)]))
            doc_rows.append(dict(doc=doc, sentence_id=v.sentence_id, n_annotators=n, min_votes=need))
        for a, v in active.items():
            per_ann[a].extend(v)
    write_bio(out / "majority.tsv", gold, EXTENDED_COLUMNS)
    write_bio(out / "union.tsv", union, EXTENDED_COLUMNS)
    (out / "sentences.jsonl").write_text("".join(json.dumps(r) + "\n" for r in doc_rows))
    for a, v in per_ann.items():
        write_bio(out / "annotators" / f"{a}.tsv", v, EXTENDED_COLUMNS)
    all_agree = pairwise_agreement_all(docs, args.min_labels)
    stats["nl"] = dict(majority=span_counts(gold), union=span_counts(union), annotators={a: span_counts(v) for a, v in per_ann.items()},
                       agreement_by_doc=agreement, agreement_pooled=all_agree,
                       dropped_labels=dict(dropped.most_common()), unknown_labels=dict(unknown.most_common()))
    print(f"NL majority: {stats['nl']['majority']['sentences']} sentences, "
          f"{stats['nl']['majority']['tokens']} tokens", flush=True)

    # ---- English (extra data; the paper's gold sentences left out)
    dropped, unknown = Counter(), Counter()
    docs = load(src / EN_EXPORT, lmap, dropped, unknown)
    docs.update(nl_english)
    in_gold = gold_final_sentences()
    out = scratch / "en"
    out.mkdir(parents=True, exist_ok=True)
    per_ann, voted, overlap = defaultdict(list), [], 0
    for doc, versions in docs.items():
        active = {a: v for a, v in versions.items() if sum(len(s.spans) for s in v) >= args.min_labels}
        if not active:
            continue
        ref = next(iter(active.values()))
        for i, s in enumerate(ref):
            if tuple(s.tokens) in in_gold:
                overlap += 1
                continue
            for a, v in active.items():
                per_ann[a].append(v[i])
            if len(active) >= 2:
                voted.append(vote([active[a][i] for a in sorted(active)], 2))
    for a, v in per_ann.items():
        write_bio(out / f"{a}.tsv", v, EXTENDED_COLUMNS)
    write_bio(out / "vote2.tsv", voted, EXTENDED_COLUMNS)
    stats["en"] = dict(left_out_in_gold_final=overlap, vote2=span_counts(voted),
                       annotators={a: span_counts(v) for a, v in per_ann.items()},
                       dropped_labels=dict(dropped.most_common()), unknown_labels=dict(unknown.most_common()))
    stats["paper_gold_columns"] = PAPER_COLUMNS
    (scratch / "stats.json").write_text(json.dumps(stats, indent=1, ensure_ascii=False))
    write_md(scratch / "stats.md", stats)
    print(f"done: {scratch}", flush=True)


def pairwise_agreement_all(docs, min_labels: int) -> dict[str, float]:
    """Pooled over documents: per column, exact-span F1 over all annotator pairs of the same document."""
    tp = Counter()
    for versions in docs.values():
        active = {a: v for a, v in versions.items() if sum(len(s.spans) for s in v) >= min_labels}
        names = sorted(active)
        for i, x in enumerate(names):
            for y in names[i + 1:]:
                for sx, sy in zip(active[x], active[y]):
                    for col in [*EXTENDED_COLUMNS, "ALL"]:
                        a = {s for s in sx.spans if col == "ALL" or s[2] == col}
                        b = {s for s in sy.spans if col == "ALL" or s[2] == col}
                        tp[(col, "tp")] += len(a & b)
                        tp[(col, "x")] += len(a ^ b)
    return {col: round(2 * tp[(col, "tp")] / (2 * tp[(col, "tp")] + tp[(col, "x")]), 3)
            if tp[(col, "tp")] + tp[(col, "x")] else None for col in [*EXTENDED_COLUMNS, "ALL"]}


def write_md(path: Path, st: dict) -> None:
    nl, en = st["nl"], st["en"]
    L = ["# INCEpTION → BIO: counts for the gate (ONE_TAGGER step 1)", "",
         f"Dutch: majority of the active annotators per document (≥ {st['min_labels']} labels, at least 2 votes).",
         f"English: extra data, {en['left_out_in_gold_final']} sentences left out because they are in `gold_final`.", "",
         "Dutch union: every span any active annotator marked; overlapping spans in a column resolved by votes "
         "(82% of Dutch disagreement is omission, not conflict).", "",
         "| column | NL majority spans | NL union spans | NL pairwise agreement (F1) | EN vote2 spans |",
         "|---|---|---|---|---|"]
    for col in st["columns"]:
        L.append(f"| {col} | {nl['majority']['spans_per_column'][col]} | {nl['union']['spans_per_column'][col]} | "
                 f"{nl['agreement_pooled'][col]} | "
                 f"{en['vote2']['spans_per_column'][col]} |")
    L += [f"| ALL | {sum(nl['majority']['spans_per_column'].values())} | "
          f"{sum(nl['union']['spans_per_column'].values())} | {nl['agreement_pooled']['ALL']} | "
          f"{sum(en['vote2']['spans_per_column'].values())} |", "",
          f"NL majority: {nl['majority']['sentences']} sentences, {nl['majority']['tokens']} tokens. "
          f"EN vote2: {en['vote2']['sentences']} sentences, {en['vote2']['tokens']} tokens.", "",
          "Dropped labels NL: " + ", ".join(f"{k} {v}" for k, v in nl["dropped_labels"].items()),
          "", "Dropped labels EN: " + ", ".join(f"{k} {v}" for k, v in en["dropped_labels"].items()), "",
          "## Per label, NL majority", ""]
    L += [f"- {k}: {v}" for k, v in nl["majority"]["spans_per_label"].items()]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
