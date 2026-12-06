"""All annotated BIO for the one-tagger experiment in one place (plans/steps/ONE_TAGGER.md; Rik, 6 Dec: "put them
all together").

One layered BIO file in the extended layout (paper columns + INGREDIENTS + INGESTION, "-" where a source never
annotated a column) and, line for line, sentences.jsonl with what each sentence is and where it may be used:

| source | lang | tier | from |
|---|---|---|---|
| en_gold | en | gold | `gold_final.tsv` (paper), `gold_index` = index in the paper's folds.json |
| en_bronze | en | bronze | INCEpTION export Oct 2026, both annotators' spans, not in gold_final |
| nl_gold | nl | gold | Dutch INCEpTION, union of the active annotators (Rik's gate), `doc` for block folds |
| nl_deepl | nl | bronze | DeepL translation of en_gold / en_bronze; `gold_index` set when translated from gold_final |

Leakage rule (ONE_TAGGER.md): a model scored on a paper fold must not train on nl_deepl rows whose gold_index is in
that fold's test or dev. Output: scratch `one_tagger/data/joint.bio.tsv` + `sentences.jsonl` + `summary.md`.
Run: env -u VIRTUAL_ENV uv run python scripts/build_joint_bio.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_io import resolve  # noqa: E402
from deepl_bio_docx import read_bio  # noqa: E402

from trifecta_annotation.adapters.inception_bio import EXTENDED_COLUMNS, UNANNOTATED, BioSentence, to_rows  # noqa: E402


def main() -> None:
    bio = Path(resolve("bio_inception"))
    deepl = Path(resolve("deepl_bio"))
    out = Path(resolve("one_tagger")) / "data"
    out.mkdir(parents=True, exist_ok=True)
    items: list[tuple[list[str], set, list[str], dict]] = []

    cols, sents = read_bio(Path.home() / "develop/extracting-food-uses/data/english/gold_final.tsv")
    for i, (t, s) in enumerate(sents):
        items.append((t, s, cols, dict(source="en_gold", lang="en", tier="gold", gold_index=i)))
    cols, sents = read_bio(bio / "en" / "vote2.tsv")
    for t, s in sents:
        items.append((t, s, cols, dict(source="en_bronze", lang="en", tier="bronze")))
    cols, sents = read_bio(bio / "nl" / "union.tsv")
    meta = [json.loads(line) for line in (bio / "nl" / "sentences.jsonl").read_text().splitlines()]
    assert len(meta) == len(sents), "nl union and sentences.jsonl out of step"
    for (t, s), m in zip(sents, meta):
        items.append((t, s, cols, dict(source="nl_gold", lang="nl", tier="gold", doc=m["doc"],
                                       sentence_id=m["sentence_id"])))
    key = json.loads((deepl / "full_key.json").read_text())
    cols, sents = read_bio(deepl / "full_nl.bio.tsv")
    # full_nl.bio.tsv holds the sentences DeepL returned, in key order; one key entry may be missing
    returned = [e for e in key if e["sid"] in set(json.loads((deepl / "full_returned_sids.json").read_text()))] \
        if (deepl / "full_returned_sids.json").exists() else None
    if returned is None or len(returned) != len(sents):
        raise SystemExit("run deepl_bio_docx.py read again: it now writes full_returned_sids.json")
    for (t, s), e in zip(sents, returned):
        m = dict(source="nl_deepl", lang="nl", tier="bronze", translated_from=e["source"])
        if e["source"] == "gold_final":
            m["gold_index"] = e["sid"]
        items.append((t, s, e["columns"], m))

    with (out / "joint.bio.tsv").open("w", encoding="utf-8") as f, (out / "sentences.jsonl").open("w") as g:
        f.write("\t".join(["token", *EXTENDED_COLUMNS]) + "\n\n")
        for t, s, cols, m in items:
            bs = BioSentence(m["source"], 0, t, {x for x in s if x[2] in EXTENDED_COLUMNS})
            for row in to_rows(bs, EXTENDED_COLUMNS):
                f.write("\t".join([row[0]] + [v if c in cols else UNANNOTATED
                                               for c, v in zip(EXTENDED_COLUMNS, row[1:])]) + "\n")
            f.write("\n")
            g.write(json.dumps(m, ensure_ascii=False) + "\n")
    c = Counter(m["source"] for *_, m in items)
    spans = Counter()
    for t, s, cols, m in items:
        for x in s:
            spans[(m["source"], x[2])] += 1
    L = ["# Joint BIO data (ONE_TAGGER)", "", "| column | " + " | ".join(c) + " |", "|---|" + "---|" * len(c)]
    for col in EXTENDED_COLUMNS:
        L.append(f"| {col} | " + " | ".join(str(spans.get((src, col), 0)) for src in c) + " |")
    L.append("| sentences | " + " | ".join(str(v) for v in c.values()) + " |")
    (out / "summary.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"-> {out}")


if __name__ == "__main__":
    main()
