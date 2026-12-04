"""Export labelled gold CSV rows to multi-column BIO TSV (English paper format).

One KWIC/snippet = one blank-line-separated sentence. Spans are anchored by
literal (or whole-word) match in ``context_text``; non-literal qualia strings
are skipped and counted in :class:`GoldBioExportStats`.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from trifecta_annotation.gold_io import row_to_annotation
from trifecta_annotation.schemas import FormalDimension, TrifectaFrame
from trifecta_annotation.stepc_span_export import find_span

BioLayout = Literal["english6", "extended7"]

HEADER_ENGLISH6 = [
    "token",
    "FOOD_ENTITY",
    "FOOD_ATTRIBUTES",
    "DESCRIPTOR",
    "COOKING_CREATION",
    "PRESERVING",
    "CURE",
]

HEADER_EXTENDED7 = [
    "token",
    "FOOD_ENTITY",
    "FOOD_ATTRIBUTES",
    "DESCRIPTOR",
    "COOKING_CREATION",
    "PRESERVING",
    "INGESTION",
    "CURE",
]

_FRAME_LU_LABEL: dict[TrifectaFrame, str] = {
    TrifectaFrame.COOKING_CREATION: "COOKING_CREATION_LU",
    TrifectaFrame.CURE: "CURE_LU",
    TrifectaFrame.PRESERVING: "PR_LU",
    TrifectaFrame.INGESTION: "INGESTION_LU",
}

# qualia CSV column -> (column name in TSV header, BIO label suffix)
_QUALIA_LABELS: dict[TrifectaFrame, list[tuple[str, str]]] = {
    TrifectaFrame.COOKING_CREATION: [
        ("COOKING_CREATION_Method", "COOKING_CREATION_Method"),
        ("COOKING_CREATION_Process", "COOKING_CREATION_Process"),
        ("COOKING_CREATION_Food_Product", "COOKING_CREATION_Food_Product"),
    ],
    TrifectaFrame.CURE: [
        ("CURE_Affliction", "CURE_Affliction"),
        ("CURE_Food_Treatment", "CURE_Food_Treatment"),
    ],
    TrifectaFrame.PRESERVING: [
        ("PR_Technique", "PR_Technique"),
        ("PR_Medium", "PR_Medium"),
        ("PR_Food_Patient", "PR_Food_Patient"),
    ],
    TrifectaFrame.INGESTION: [
        ("INGESTION_Context", "INGESTION_Context"),
        ("INGESTION_Ingestor", "INGESTION_Ingestor"),
        ("INGESTION_Manner", "INGESTION_Manner"),
        ("INGESTION_Food_Patient", "INGESTION_Food_Ingestible"),
        ("INGESTION_Purpose", "INGESTION_Purpose"),
    ],
}

_FRAME_COL: dict[TrifectaFrame, str] = {
    TrifectaFrame.COOKING_CREATION: "COOKING_CREATION",
    TrifectaFrame.CURE: "CURE",
    TrifectaFrame.PRESERVING: "PRESERVING",
    TrifectaFrame.INGESTION: "INGESTION",
}

_FORMAL_BIO: dict[FormalDimension, str] = {
    FormalDimension.FOOD_UNIT: "FOOD_Unit",
    FormalDimension.FOOD_CONSTITUENT_PART: "FOOD_Constituent_Part",
    FormalDimension.FOOD_DESCRIPTOR: "FOOD_Descriptor",
    FormalDimension.FOOD_WHOLE: "FOOD_Whole",
}


@dataclass
class GoldBioExportStats:
    rows_in: int = 0
    sentences_written: int = 0
    skipped_unlabelled: int = 0
    skipped_dropped: int = 0
    skipped_empty_context: int = 0
    unanchored_target: int = 0
    unanchored_lexical_unit: int = 0
    nonliteral_qualia: int = 0
    ingestion_requires_extended: int = 0
    notes: list[str] = field(default_factory=list)


def bio_header(layout: BioLayout = "extended7") -> list[str]:
    return HEADER_EXTENDED7 if layout == "extended7" else HEADER_ENGLISH6


def tokenize_whitespace(text: str) -> list[tuple[str, int, int]]:
    return [(m.group(0), m.start(), m.end()) for m in re.finditer(r"\S+", text)]


def find_word_span(context_text: str, word: str) -> tuple[int, int] | None:
    needle = word.strip()
    if not needle:
        return None
    pattern = re.compile(rf"\b({re.escape(needle)})\b", re.IGNORECASE)
    match = pattern.search(context_text)
    if match:
        return match.start(), match.end()
    return find_span(context_text, needle)


def _char_span_to_token_indices(
    tokens: list[tuple[str, int, int]],
    start: int,
    end: int,
) -> tuple[int, int] | None:
    if end <= start:
        return None
    first = last = None
    for i, (_, ts, te) in enumerate(tokens):
        if te <= start:
            continue
        if ts >= end:
            break
        if first is None:
            first = i
        last = i
    if first is None or last is None:
        return None
    return first, last


def _tag_col_index(header: list[str], column: str) -> int:
    """Index into tag columns only (excludes leading ``token`` column)."""
    try:
        return header.index(column) - 1
    except ValueError as exc:
        raise ValueError(f"column {column!r} not in BIO header {header}") from exc


class _BioGrid:
    def __init__(self, n_tokens: int, n_cols: int) -> None:
        self._cells: list[list[list[str]]] = [[[] for _ in range(n_cols)] for _ in range(n_tokens)]

    def add_span(self, col: int, tok_start: int, tok_end: int, bio_label: str) -> None:
        for t in range(tok_start, tok_end + 1):
            prefix = "B" if t == tok_start else "I"
            tag = f"{prefix}-{bio_label}"
            labels = self._cells[t][col]
            if tag not in labels:
                labels.append(tag)

    def render(self) -> list[list[str]]:
        rows: list[list[str]] = []
        for token_labels in self._cells:
            row = ["O"] * len(token_labels)
            for c, labels in enumerate(token_labels):
                row[c] = "|".join(labels) if labels else "O"
            rows.append(row)
        return rows


def row_to_bio_sentence(
    row: dict[str, Any],
    *,
    layout: BioLayout = "extended7",
    stats: GoldBioExportStats | None = None,
) -> list[str] | None:
    """Return BIO data rows (one token per row) without header, or None to skip."""
    ann = row_to_annotation(row)
    if ann is None:
        if stats:
            stats.skipped_unlabelled += 1
        return None
    if ann.dropped:
        if stats:
            stats.skipped_dropped += 1
        return None

    context = (ann.provenance.context_text or "").strip()
    if not context:
        if stats:
            stats.skipped_empty_context += 1
        return None

    header = bio_header(layout)
    tokens = tokenize_whitespace(context)
    if not tokens:
        if stats:
            stats.skipped_empty_context += 1
        return None

    n_cols = len(header) - 1
    grid = _BioGrid(len(tokens), n_cols)

    target = (ann.provenance.target_word or "").strip()
    if ann.step_a and ann.step_a.is_food_entity and target:
        span = find_word_span(context, target)
        if span is None:
            if stats:
                stats.unanchored_target += 1
        else:
            idx = _char_span_to_token_indices(tokens, span[0], span[1])
            if idx:
                grid.add_span(_tag_col_index(header, "FOOD_ENTITY"), idx[0], idx[1], "FOOD_LU")

    if ann.step_a and ann.step_a.formal_dimension:
        fd = ann.step_a.formal_dimension
        bio = _FORMAL_BIO.get(fd)
        if bio and target:
            span = find_word_span(context, target)
            if span:
                idx = _char_span_to_token_indices(tokens, span[0], span[1])
                if idx:
                    grid.add_span(_tag_col_index(header, "FOOD_ATTRIBUTES"), idx[0], idx[1], bio)

    frame = ann.step_b.selected_frame if ann.step_b else None
    lexical_unit = (ann.step_b.lexical_unit if ann.step_b else "") or ""

    if frame and frame != TrifectaFrame.NONE:
        col_name = _FRAME_COL[frame]
        if frame == TrifectaFrame.INGESTION and layout == "english6":
            if stats:
                stats.ingestion_requires_extended += 1
        elif col_name in header:
            lu_label = _FRAME_LU_LABEL[frame]
            if lexical_unit:
                span = find_word_span(context, lexical_unit)
                if span is None:
                    if stats:
                        stats.unanchored_lexical_unit += 1
                else:
                    idx = _char_span_to_token_indices(tokens, span[0], span[1])
                    if idx:
                        grid.add_span(_tag_col_index(header, col_name), idx[0], idx[1], lu_label)

            if col_name in header:
                for csv_col, bio_label in _QUALIA_LABELS.get(frame, []):
                    value = str(row.get(csv_col) or "").strip()
                    if not value:
                        continue
                    span = find_span(context, value) or find_word_span(context, value)
                    if span is None:
                        if stats:
                            stats.nonliteral_qualia += 1
                        continue
                    idx = _char_span_to_token_indices(tokens, span[0], span[1])
                    if idx is None:
                        if stats:
                            stats.nonliteral_qualia += 1
                        continue
                    grid.add_span(_tag_col_index(header, col_name), idx[0], idx[1], bio_label)

    tag_rows = grid.render()
    return [[tokens[i][0], *tag_rows[i]] for i in range(len(tokens))]


def export_gold_csv_to_bio_tsv(
    rows: list[dict[str, Any]],
    path: str | Path,
    *,
    layout: BioLayout = "extended7",
) -> GoldBioExportStats:
    stats = GoldBioExportStats(rows_in=len(rows))
    header = bio_header(layout)
    sentences: list[list[list[str]]] = []

    for row in rows:
        sent = row_to_bio_sentence(row, layout=layout, stats=stats)
        if sent:
            sentences.append(sent)
            stats.sentences_written += 1

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        fh.write("\t".join(header) + "\n\n")
        for sent in sentences:
            for row in sent:
                fh.write("\t".join(row) + "\n")
            fh.write("\n")
    return stats


def load_gold_csv_rows(path: str | Path) -> list[dict[str, Any]]:
    with Path(path).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))