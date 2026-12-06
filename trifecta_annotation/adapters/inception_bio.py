"""INCEpTION (WebAnno TSV 3.3) -> layered BIO in the English paper's layout (plans/steps/ONE_TAGGER.md, step 1).

Works on the raw token spans, not on the gold CSV, so multi-token spans survive (``gold_bio_export.py`` anchors by
literal substring and loses them). Output layout = ``extracting-food-uses/data/english/gold_final.tsv``: a token
column plus one column per layer family, B-/I- tags, overlapping spans in one column joined with ``|`` (level 0 first).

Label policy: ``LABEL_MAP`` sends a raw INCEpTION label to (column, label) or drops it (None). ``EXTRA_MAP`` holds the
Dutch-motivated additions (INGR_* into the cooking column, INGESTION as a 7th column); ``label_map(extended=False)``
gives the paper's scheme only, so the English conversion can be checked against ``gold_final.tsv``.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from trifecta_annotation.adapters.inception_tsv import parse_webanno_tsv

PAPER_COLUMNS = ["FOOD_ENTITY", "FOOD_ATTRIBUTES", "DESCRIPTOR", "COOKING_CREATION", "PRESERVING", "CURE"]
EXTENDED_COLUMNS = [*PAPER_COLUMNS, "INGREDIENTS", "INGESTION"]
UNANNOTATED = "-"  # cell value for a column a source never annotated (English gold has no INGR/INGESTION): masked in training

LABEL_MAP: dict[str, tuple[str, str] | None] = {
    "FOOD_LU": ("FOOD_ENTITY", "FOOD_LU"),
    "FOOD_Unit": ("FOOD_ATTRIBUTES", "FOOD_Unit"),
    "FOOD_Count": ("FOOD_ATTRIBUTES", "FOOD_Count"),
    "FOOD_Constituent_Part": ("FOOD_ATTRIBUTES", "FOOD_Constituent_Part"),
    "DESCR_Neutral": ("DESCRIPTOR", "DESCR_Neutral"),
    "DESCR_Positive": ("DESCRIPTOR", "DESCR_Positive"),
    "DESCR_Negative": ("DESCRIPTOR", "DESCR_Negative"),
    "COOKING_CREATION_LU": ("COOKING_CREATION", "COOKING_CREATION_LU"),
    "COOKING_CREATION_Food_Material": ("COOKING_CREATION", "COOKING_CREATION_Food_Material"),
    "COOKING_CREATION_Food_Product": ("COOKING_CREATION", "COOKING_CREATION_Food_Product"),
    "COOKING_CREATION_Produced_Food": ("COOKING_CREATION", "COOKING_CREATION_Food_Product"),
    "PR_LU": ("PRESERVING", "PR_LU"),
    "PR_Medium": ("PRESERVING", "PR_Medium"),
    "PR_Food_Patient": ("PRESERVING", "PR_Food_Patient"),
    "CURE_LU": ("CURE", "CURE_LU"),
    "CURE_Affliction": ("CURE", "CURE_Affliction"),
    "CURE_Food_Treatment": ("CURE", "CURE_Food_Treatment"),
    "CURE_Patient": ("CURE", "CURE_Patient"),
    "CURE_Body_Part": ("CURE", "CURE_Body_Part"),
    "CURE_Healer": ("CURE", "CURE_Healer"),
    # not in the paper's scheme
    "FOOD_Descriptor": None, "COOKING_CREATION_Cook": None, "PR_Agent": None, "CONJ": None,
    "MET_expression": None, "MET_Food_LU": None, "LIT_Food_LU": None, "INGR_Descriptor": None,
    "INGR_Material_LU": None, "INGR_Food_Product": None,
    "INGESTION_LU": None, "INGESTION_Ingestor": None, "INGESTION_Food_Ingestible": None,
}
EXTRA_MAP: dict[str, tuple[str, str] | None] = {
    # Own column, not folded into COOKING_CREATION_Food_Material (5 Dec: checked against gold_final, the paper left
    # INGR_* out: folding it in drops precision vs gold 0.82 -> 0.77 with no recall gain). Merging stays a later choice.
    "INGR_Material_LU": ("INGREDIENTS", "INGR_Material"),
    "INGR_Food_Product": ("INGREDIENTS", "INGR_Food_Product"),
    "INGESTION_LU": ("INGESTION", "INGESTION_LU"),
    "INGESTION_Ingestor": ("INGESTION", "INGESTION_Ingestor"),
    "INGESTION_Food_Ingestible": ("INGESTION", "INGESTION_Food_Patient"),
}

_ID = re.compile(r"^(.*?)\[(\d+)\]$")

Span = tuple[int, int, str, str]  # start, end (exclusive), column, label


def label_map(*, extended: bool) -> dict[str, tuple[str, str] | None]:
    return {**LABEL_MAP, **EXTRA_MAP} if extended else dict(LABEL_MAP)


@dataclass
class BioSentence:
    doc: str
    sentence_id: int
    tokens: list[str]
    spans: set[Span] = field(default_factory=set)
    source: str = ""  # annotator, or "vote:k/n"

    def key(self) -> tuple[str, int]:
        return self.doc, self.sentence_id


def read_spans(path: Path, doc: str, lmap: dict[str, tuple[str, str] | None],
               dropped: Counter | None = None, unknown: Counter | None = None) -> list[BioSentence]:
    """Sentences with mapped spans. Tokens sharing ``label[n]`` form one span; a label without ``[n]`` is one token."""
    out = []
    for s in parse_webanno_tsv(path, keep_span_ids=True):
        toks = [t for t in s.tokens if "." not in t.token_id]  # "1-3.1" = sub-token rows, not words
        groups: dict[tuple[str, str], list[int]] = {}
        for i, t in enumerate(toks):
            for raw in t.layers:
                m = _ID.match(raw)
                lab, sid = (m.group(1), m.group(2)) if m else (raw, f"tok{i}")
                groups.setdefault((lab, sid), []).append(i)
        spans: set[Span] = set()
        for (lab, _), idx in groups.items():
            if lab not in lmap:
                if unknown is not None:
                    unknown[lab] += 1
                continue
            tgt = lmap[lab]
            if tgt is None:
                if dropped is not None:
                    dropped[lab] += 1
                continue
            spans.add((min(idx), max(idx) + 1, *tgt))
        out.append(BioSentence(doc, s.sentence_id, [t.surface for t in toks], spans, path.stem))
    return out


def _levels(spans: Iterable[Span]) -> list[tuple[Span, int]]:
    """Level per span within its column: longest first, each in the lowest level where it overlaps nothing."""
    placed: list[tuple[Span, int]] = []
    for sp in sorted(spans, key=lambda x: (x[2], x[0], -(x[1] - x[0]), x[3])):
        lv = 0
        while any(o[2] == sp[2] and l == lv and o[0] < sp[1] and sp[0] < o[1] for o, l in placed):
            lv += 1
        placed.append((sp, lv))
    return placed


def to_rows(sent: BioSentence, columns: Sequence[str]) -> list[list[str]]:
    n = len(sent.tokens)
    grid: dict[tuple[str, int], list[str]] = {}
    for (a, b, col, lab), lv in _levels(sent.spans):
        if col not in columns:
            continue
        cells = grid.setdefault((col, lv), ["O"] * n)
        cells[a] = f"B-{lab}"
        for i in range(a + 1, b):
            cells[i] = f"I-{lab}"
    rows = []
    for i, tok in enumerate(sent.tokens):
        row = [tok]
        for col in columns:
            lvls = sorted(lv for c, lv in grid if c == col)
            row.append("|".join(grid[(col, lv)][i] for lv in lvls) if lvls else "O")
        rows.append(row)
    return rows


def write_bio(path: Path, sents: Sequence[BioSentence], columns: Sequence[str]) -> None:
    with Path(path).open("w", encoding="utf-8") as f:
        f.write("\t".join(["token", *columns]) + "\n\n")
        for s in sents:
            for row in to_rows(s, columns):
                f.write("\t".join(row) + "\n")
            f.write("\n")


def vote(versions: Sequence[BioSentence], min_votes: int) -> BioSentence:
    """Spans that at least ``min_votes`` annotators marked identically (start, end, column, label)."""
    c = Counter(sp for v in versions for sp in v.spans)
    first = versions[0]
    return BioSentence(first.doc, first.sentence_id, first.tokens, {sp for sp, k in c.items() if k >= min_votes},
                       f"vote:{min_votes}/{len(versions)}")


def span_f1(a: set[Span], b: set[Span]) -> tuple[int, int, int]:
    return len(a & b), len(a - b), len(b - a)


def pairwise_agreement(by_annotator: dict[str, list[BioSentence]], columns: Sequence[str]) -> dict[str, float]:
    """Mean pairwise exact-span F1 per column over annotator pairs (the noise floor for a tagger)."""
    out = {}
    for col in [*columns, "ALL"]:
        tp = fp = fn = 0
        for x, y in combinations(sorted(by_annotator), 2):
            for sx, sy in zip(by_annotator[x], by_annotator[y]):
                a = {s for s in sx.spans if col == "ALL" or s[2] == col}
                b = {s for s in sy.spans if col == "ALL" or s[2] == col}
                t, p, n = span_f1(a, b)
                tp, fp, fn = tp + t, fp + p, fn + n
        out[col] = round(2 * tp / (2 * tp + fp + fn), 3) if tp + fp + fn else float("nan")
    return out


def union_resolved(versions: Sequence[BioSentence]) -> BioSentence:
    """Every span any annotator marked; where spans in one column overlap, the one with most votes wins (then the
    longer). Dutch disagreement is 82% omission (5 Dec), so a majority vote drops spans that are right."""
    c = Counter(sp for v in versions for sp in v.spans)
    kept: list[Span] = []
    for sp in sorted(c, key=lambda x: (-c[x], -(x[1] - x[0]), x)):
        if not any(o[2] == sp[2] and o[0] < sp[1] and sp[0] < o[1] for o in kept):
            kept.append(sp)
    first = versions[0]
    return BioSentence(first.doc, first.sentence_id, first.tokens, set(kept), f"union:{len(versions)}")
