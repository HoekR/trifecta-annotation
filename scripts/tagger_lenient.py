"""Exact vs lenient span scoring of the step-3 tagger runs (plans/steps/ONE_TAGGER.md; Rik, 7 Dec: "maak ook een milde
telling met gedeeltelijke overlap").

Three ways to count, per run, language and layer (pooled over the 5 folds):
- exact:          same first and last word, same label (the paper's convention; the numbers reported so far);
- overlap:        same label, at least one word in common (MAGERE + TOMATENSOEP against MAGERE TOMATENSOEP: two hits);
- overlap, frame: at least one word in common, any label of the same layer (frame right, role wrong still counts).
Lenient precision = share of predicted spans that overlap a gold span; lenient recall = share of gold spans that a
predicted span overlaps. No one-to-one pairing: one long gold span found as two pieces counts once for recall and
twice for precision, the usual "partial match" reading.

Run: env -u VIRTUAL_ENV uv run python scripts/tagger_lenient.py
Output: scratch `one_tagger/joint_cv/lenient.{json,md}`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

from trifecta_annotation.tagger import UNANNOTATED, read_conll, spans  # noqa: E402

LAYERS = ["FOOD_ENTITY", "FOOD_ATTRIBUTES", "DESCRIPTOR", "COOKING_CREATION", "PRESERVING", "CURE", "CURE__L1",
          "INGREDIENTS", "INGESTION"]
MODES = ("exact", "overlap", "overlap, frame")


def f1(p: float, r: float) -> float:
    return 2 * p * r / (p + r) if p + r else 0.0


def count(gold, pred) -> dict:
    """{(layer, mode): [pred_ok, pred_n, gold_ok, gold_n]} over sentence pairs."""
    c = {(lay, m): [0, 0, 0, 0] for lay in [*LAYERS, "all"] for m in MODES}
    for g, p in zip(gold, pred):
        for j, lay in enumerate(LAYERS):
            if g and g[0][1 + j] == UNANNOTATED:
                continue
            gs, ps = spans([r[1 + j] for r in g]), spans([r[1 + j] for r in p])
            for m in MODES:
                def ok(a, b):
                    if m == "exact":
                        return a == b
                    hit = a[0] < b[1] and b[0] < a[1]
                    return hit and (m == "overlap, frame" or a[2] == b[2])
                pok = sum(any(ok(x, y) for y in gs) for x in ps)
                gok = sum(any(ok(y, x) for x in ps) for y in gs)
                for key in ((lay, m), ("all", m)):
                    v = c[key]
                    v[0] += pok
                    v[1] += len(ps)
                    v[2] += gok
                    v[3] += len(gs)
    return c


def main() -> None:
    root = Path(resolve("one_tagger")) / "joint_cv"
    runs = sorted(d for d in root.iterdir() if d.is_dir() and all((d / f"fold_{k}" / "pred_nl.tsv").exists()
                                                                   for k in range(1, 6)))
    out, L = [], ["# Exact vs lenient span scores (pooled over 5 folds)", "",
                  "F1 (precision / recall). exact = same words, same label; overlap = same label, a word in common; "
                  "overlap, frame = a word in common, any label of the same layer.", ""]
    for d in runs:
        for lang in ("en", "nl"):
            gold, pred = [], []
            for k in range(1, 6):
                gold += read_conll(d / f"fold_{k}" / f"gold_{lang}.tsv")
                pred += read_conll(d / f"fold_{k}" / f"pred_{lang}.tsv")
            c = count(gold, pred)
            for (lay, m), (po, pn, go, gn) in c.items():
                if gn:
                    p, r = po / pn if pn else 0.0, go / gn
                    out.append(dict(run=d.name, lang=lang, layer=lay, mode=m, f1=round(f1(p, r), 4), p=round(p, 4),
                                    r=round(r, 4), gold_spans=gn))
    (root / "lenient.json").write_text(json.dumps(out, indent=1))
    get = {(o["run"], o["lang"], o["layer"], o["mode"]): o for o in out}
    L += ["## All layers", "", "| run | lang | " + " | ".join(MODES) + " |", "|---|---|" + "---|" * len(MODES)]
    for d in runs:
        for lang in ("en", "nl"):
            L.append(f"| {d.name} | {lang} | " + " | ".join(
                f"{get[(d.name, lang, 'all', m)]['f1']:.2f} ({get[(d.name, lang, 'all', m)]['p']:.2f} / "
                f"{get[(d.name, lang, 'all', m)]['r']:.2f})" for m in MODES) + " |")
    for d in runs:
        L += ["", f"## {d.name}, per layer", "", "| layer | lang | gold spans | " + " | ".join(MODES) + " |",
              "|---|---|---|" + "---|" * len(MODES)]
        for lang in ("en", "nl"):
            for lay in LAYERS:
                if (d.name, lang, lay, "exact") in get:
                    e = get[(d.name, lang, lay, "exact")]
                    L.append(f"| {lay} | {lang} | {e['gold_spans']} | " + " | ".join(
                        f"{get[(d.name, lang, lay, m)]['f1']:.2f}" for m in MODES) + " |")
    (root / "lenient.md").write_text("\n".join(L) + "\n")
    print("\n".join(L[: 8 + 2 * len(runs)]))
    print(f"-> {root / 'lenient.md'}")


if __name__ == "__main__":
    main()
