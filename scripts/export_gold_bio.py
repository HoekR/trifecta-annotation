#!/usr/bin/env python3
"""Export labelled gold CSV rows to multi-column BIO TSV (no training step)."""

from __future__ import annotations

import argparse
import json

from data_io import resolve
from data_io.jsonl_io import save_semi_structured

from trifecta_annotation.adapters.gold_bio_export import (
    export_gold_csv_to_bio_tsv,
    load_gold_csv_rows,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export hand gold CSV to BIO TSV aligned with extracting-food-uses.",
    )
    parser.add_argument(
        "--input-logical",
        default="trifecta_gold_csv",
        help="Manifest logical name for gold CSV (default: trifecta_gold_csv)",
    )
    parser.add_argument(
        "--input-path",
        default=None,
        help="Override path to gold CSV (instead of resolve)",
    )
    parser.add_argument(
        "--output-logical",
        default="trifecta_gold_bio",
        help="Manifest logical name for BIO TSV (default: trifecta_gold_bio)",
    )
    parser.add_argument(
        "--output-path",
        default=None,
        help="Write BIO TSV here (overrides --output-logical)",
    )
    parser.add_argument(
        "--stats-logical",
        default="trifecta_gold_bio_stats",
        help="Manifest logical name for export stats JSON",
    )
    parser.add_argument(
        "--layout",
        choices=("extended7", "english6"),
        default="extended7",
        help="extended7 adds INGESTION column for Dutch; english6 matches gold_final.tsv",
    )
    args = parser.parse_args()

    csv_path = args.input_path or resolve(args.input_logical)
    rows = load_gold_csv_rows(csv_path)
    out_path = args.output_path or resolve(args.output_logical)
    stats = export_gold_csv_to_bio_tsv(rows, out_path, layout=args.layout)
    stats_path = save_semi_structured(
        {"layout": args.layout, **stats.__dict__},
        logical_name=args.stats_logical,
        script=__file__,
    )
    print(out_path)
    print(stats_path)
    print(json.dumps(stats.__dict__, indent=2))


if __name__ == "__main__":
    main()