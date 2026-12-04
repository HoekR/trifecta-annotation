"""Tests for gold CSV → BIO TSV export."""

from __future__ import annotations

from pathlib import Path

from trifecta_annotation.adapters.gold_bio_export import (
    export_gold_csv_to_bio_tsv,
    find_word_span,
    row_to_bio_sentence,
    tokenize_whitespace,
)


def test_find_word_span_and_tokenize() -> None:
    text = "Neemt honing en kookt die in water."
    tokens = tokenize_whitespace(text)
    assert [t[0] for t in tokens] == ["Neemt", "honing", "en", "kookt", "die", "in", "water."]
    span = find_word_span(text, "honing")
    assert span == (6, 12)


def _cooking_row() -> dict[str, str]:
    return {
        "record_id": "bio_export_test_1",
        "corpus": "test",
        "target_word": "honing",
        "context_text": "Neemt honing en kookt die in water.",
        "labelled": "true",
        "is_food_entity": "true",
        "is_metaphor": "false",
        "dropped": "false",
        "selected_frame": "COOKING_CREATION",
        "lexical_unit": "kookt",
        "COOKING_CREATION_Method": "",
        "COOKING_CREATION_Process": "",
        "COOKING_CREATION_Food_Product": "water",
        "CURE_Affliction": "",
        "CURE_Food_Treatment": "",
        "PR_Technique": "",
        "PR_Medium": "",
        "PR_Food_Patient": "",
        "INGESTION_Context": "",
        "INGESTION_Ingestor": "",
        "INGESTION_Manner": "",
        "INGESTION_Food_Patient": "",
        "INGESTION_Purpose": "",
    }


def test_row_to_bio_sentence_spans() -> None:
    sent = row_to_bio_sentence(_cooking_row(), layout="extended7")
    assert sent is not None
    by_tok = {r[0]: r for r in sent}
    assert by_tok["honing"][1] == "B-FOOD_LU"
    assert by_tok["kookt"][4] == "B-COOKING_CREATION_LU"
    # product substring "water" without trailing period on last token
    assert "B-COOKING_CREATION_Food_Product" in by_tok["water."][4]


def test_export_skips_unlabelled(tmp_path: Path) -> None:
    row = _cooking_row()
    row["labelled"] = "false"
    out = tmp_path / "out.bio.tsv"
    stats = export_gold_csv_to_bio_tsv([row], out)
    assert stats.sentences_written == 0
    assert stats.skipped_unlabelled == 1
    text = out.read_text(encoding="utf-8")
    assert text.count("\n\n") == 1  # header blank only; no sentence blank
    assert "Neemt" not in text


def test_export_writes_file(tmp_path: Path) -> None:
    out = tmp_path / "gold.bio.tsv"
    stats = export_gold_csv_to_bio_tsv([_cooking_row()], out, layout="english6")
    assert stats.sentences_written == 1
    body = out.read_text(encoding="utf-8")
    assert "FOOD_ENTITY\tFOOD_ATTRIBUTES" in body
    assert "B-FOOD_LU" in body