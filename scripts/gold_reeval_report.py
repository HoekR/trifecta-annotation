"""Numbers for the gold re-eval report (weekend 5–6 Dec 2026; plans/steps/GOLD_INGR_FIX.md).

Four evaluations (new/old predictions × new/old gold) via `run_eval`, plus on matched rows: Step B confusion
matrix, NONE rate, and Step B accuracy by corpus frequency band of the target's thesaurus entry
(`foodstuff_occurrence_overview`). Writes docs/evidence/gold_ingr_fix/reeval_numbers.json.

Run: env -u VIRTUAL_ENV uv run python scripts/gold_reeval_report.py
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import load_jsonl, resolve  # noqa: E402

from trifecta_annotation.english_hint import resolve_glossary_path  # noqa: E402
from trifecta_annotation.eval import run_eval  # noqa: E402
from trifecta_annotation.glossary import read_glossary_csv  # noqa: E402
from trifecta_annotation.gold_io import load_gold_records  # noqa: E402
from trifecta_annotation.normalize import normalize_hist_dutch  # noqa: E402
from trifecta_annotation.spelling_key import key, loose_key  # noqa: E402
from trifecta_annotation.vocabulary import alt_label_index, load_food_terms  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "gold_ingr_fix" / "reeval_numbers.json"
GOLDS = {"new": "trifecta_gold", "old": "trifecta_gold_pre_ingr_fix"}
PREDS = {"new": "gold_predictions_post_ingr_fix", "old": "gold_predictions_pre_ingr_fix"}
FRAMES = ["COOKING_CREATION", "CURE", "INGESTION", "PRESERVING", "NONE"]
BANDS = [(0, 100, "< 100"), (100, 1_000, "100–999"), (1_000, 10_000, "1k–9,999"), (10_000, 10**12, "≥ 10k")]


def _frame(rec: dict) -> str | None:
    if rec.get("dropped"):
        return "dropped"
    b = rec.get("step_b") or {}
    f = b.get("selected_frame")
    return f.value if hasattr(f, "value") else f


def _rid(rec: dict) -> str:
    return (rec.get("provenance") or {}).get("record_id", "")


def _band(n: float) -> str:
    for lo, hi, lab in BANDS:
        if lo <= n < hi:
            return lab
    return "unknown"


VOWELS = "aeiou"
_EN = set("the and of to in with it a is be that for as or this them they".split())
_NL = set("de het een en van te met in is dat op zijn men die deze wordt worden".split())


def _lang(rec: dict) -> str:
    """'en' or 'nl' from the context's function words; unclear -> the export path (INCEpTION English export), else nl
    (the unclear rows are Latin/Dutch lists in Dutch sources)."""
    p = rec.get("provenance") or {}
    w = re.findall(r"[a-zà-ÿ]+", str(p.get("context_text") or "").lower())
    e, n = sum(x in _EN for x in w), sum(x in _NL for x in w)
    if e != n:
        return "en" if e > n else "nl"
    sp = str(p.get("source_path") or "").lower()
    return "en" if ("/en" in sp or "_en" in sp) else "nl"


class EnglishLookup:
    """English target -> mention count in the Trifecta-event English vocabulary (77 works, MacBERTh output;
    plans/steps/TWO_SIDED_VOCAB.md). Counts are model mentions, not raw corpus counts."""

    def __init__(self) -> None:
        f = pd.read_csv(resolve("event_en_food_terms"), sep="\t", usecols=["term", "total"])
        self.tot = dict(zip(f.term.astype(str).str.lower(), f.total))

    def __call__(self, word: str) -> int | None:
        w = (word or "").strip().lower()
        for c in (w, w[:-1] if w.endswith("s") else None, w[:-2] if w.endswith("es") else None,
                  w[:-3] + "y" if w.endswith("ies") else None):
            if c and c in self.tot:
                return int(self.tot[c])
        return None


def _plural_stems(w: str) -> list[str]:
    """Dutch plural -> singular candidates: kersen->kers, bessen->bes, tomaten->tomaat, peren->peer."""
    out = [w[: -len(e)] for e in ("en", "s", "'s", "e") if w.endswith(e) and len(w) - len(e) >= 3]
    if w.endswith("eren") and len(w) >= 6:
        out.append(w[:-4])  # eieren -> ei
    if w.endswith("en") and len(w) >= 5:
        st = w[:-2]
        if len(st) >= 2 and st[-1] == st[-2] and st[-1] not in VOWELS:
            out.append(st[:-1])  # bessen -> bes
        if len(st) >= 2 and st[-2] in VOWELS and st[-1] not in VOWELS and (len(st) < 3 or st[-3] not in VOWELS):
            out.append(st[:-1] + st[-2] + st[-1])  # tomaten -> tomaat
    return out


class TargetLookup:
    """Gold target word -> (route, canonical thesaurus entry), using the pipeline's own less-literal tools:
    alias index, historical-Dutch normaliser, spelling key, Dutch plurals, English glossary, compound head."""

    def __init__(self) -> None:
        self.idx = alt_label_index(load_food_terms())
        self.kidx: dict[str, str] = {}
        self.lidx: dict[str, str] = {}
        for a, c in self.idx.items():
            self.kidx.setdefault(key(a), c)
            self.lidx.setdefault(loose_key(a), c)
        self.en: dict[str, str] = {}
        gp = resolve_glossary_path()
        if gp is not None:
            for _, r in read_glossary_csv(gp).iterrows():
                e = str(r.get("pref_label_en") or "").strip().lower()
                n = str(r.get("pref_label") or "").strip().lower()
                if e and n in self.idx:
                    self.en.setdefault(e, self.idx[n])
        self.heads = sorted((a for a in self.idx if len(a) >= 4 and " " not in a), key=len, reverse=True)

    def __call__(self, word: str) -> tuple[str, str | None]:
        w0 = (word or "").strip().lower()
        w = normalize_hist_dutch(w0)
        for route, cand in (("exact", w0), ("normalised", w)):
            if cand in self.idx:
                return route, self.idx[cand]
        if key(w) in self.kidx:
            return "spelling key", self.kidx[key(w)]
        if loose_key(w) in self.lidx:
            return "spelling key", self.lidx[loose_key(w)]
        for st in _plural_stems(w):
            if st in self.idx:
                return "plural", self.idx[st]
            if key(st) in self.kidx:
                return "plural", self.kidx[key(st)]
        for cand in (w, w[:-1] if w.endswith("s") else None, w[:-2] if w.endswith("es") else None,
                     w[:-3] + "y" if w.endswith("ies") else None):
            if cand and cand in self.en:
                return "english glossary", self.en[cand]
        for h in self.heads:
            if w.endswith(h) and len(w) - len(h) >= 2:
                return "compound head", self.idx[h]
        return "not matched", None


def main() -> None:
    res: dict = {"evals": {}, "matched": {}}
    for gk, g in GOLDS.items():
        for pk, p in PREDS.items():
            if not Path(resolve(p)).exists():
                continue
            m, _ = run_eval(gold_logical=g, predictions_logical=p, script=__file__)
            import dataclasses
            m = m.model_dump() if hasattr(m, "model_dump") else dataclasses.asdict(m)
            res["evals"][f"pred_{pk}__gold_{gk}"] = {k: m.get(k) for k in (
                "total", "step_a_entity_accuracy", "step_b_accuracy", "step_b_per_frame_precision",
                "step_b_per_frame_recall", "step_b_per_frame_f1", "dropout_agreement")}
            print(f"pred={pk} gold={gk}: n={m.get('total')} step B acc={m.get('step_b_accuracy')}", flush=True)

    occ = pd.read_csv(resolve("foodstuff_occurrence_overview"), usecols=["canonical_pref_label", "match_count"])
    freq = occ.groupby("canonical_pref_label").match_count.sum().to_dict()
    look = TargetLookup()
    look_en = EnglishLookup()
    routes: Counter = Counter()
    unmatched: Counter = Counter()

    for gk, g in GOLDS.items():
        gold = {_rid(r): r for r in load_gold_records(gold_logical=g)}
        for pk, p in PREDS.items():
            if not Path(resolve(p)).exists():
                continue
            pred = {_rid(r): r for r in load_jsonl(resolve(p))}
            rows = []
            for k, gr in gold.items():
                gf = _frame(gr)
                if k not in pred or gf in (None, "dropped"):
                    continue
                word = (gr.get("provenance") or {}).get("target_word") or ""
                lang = _lang(gr)
                route, c = look(word)
                band = _band(freq.get(c, 0)) if c else "not matched"
                group = "English (glossary)" if route == "english glossary" else (
                    "Dutch" if c else "not matched")
                n_en = look_en(word) if lang == "en" else None
                band_en = _band(n_en) if n_en is not None else "not matched"
                band_lang = band if lang == "nl" else band_en
                if gk == "new" and pk == "new":
                    routes[route] += 1
                    if not c:
                        unmatched[word.lower()] += 1
                rows.append(dict(rid=k, gold=gf, pred=_frame(pred[k]) or "missing", band=band, group=group,
                                 lang=lang, band_lang=band_lang))
            d = pd.DataFrame(rows)
            if d.empty:
                continue
            key = f"pred_{pk}__gold_{gk}"
            cm = pd.crosstab(d.gold, d.pred)
            ok = d.assign(ok=d.gold == d.pred)
            band = ok.groupby("band").agg(n=("ok", "size"), accuracy=("ok", "mean"))
            gband = ok.groupby(["group", "band"]).agg(n=("ok", "size"), accuracy=("ok", "mean"))
            lband = ok.groupby(["lang", "band_lang"]).agg(n=("ok", "size"), accuracy=("ok", "mean"))
            lacc = ok.groupby("lang").agg(n=("ok", "size"), accuracy=("ok", "mean"))
            lnone = {lg: float((x[x.gold == "NONE"].pred == "NONE").mean()) if (x.gold == "NONE").any() else None
                     for lg, x in d.groupby("lang")}
            lf1 = {}
            for lg, x in d.groupby("lang"):
                lf1[lg] = {}
                for fr in FRAMES:
                    tp = int(((x.gold == fr) & (x.pred == fr)).sum())
                    pp, gg = int((x.pred == fr).sum()), int((x.gold == fr).sum())
                    pr, rc = (tp / pp if pp else 0.0), (tp / gg if gg else 0.0)
                    lf1[lg][fr] = dict(n_gold=gg, f1=(2 * pr * rc / (pr + rc)) if pr + rc else 0.0)
            res["matched"][key] = dict(
                n=len(d), accuracy=float((d.gold == d.pred).mean()),
                gold_dist=dict(Counter(d.gold)), pred_dist=dict(Counter(d.pred)),
                none_rate_pred=float((d.pred == "NONE").mean()), none_rate_gold=float((d.gold == "NONE").mean()),
                gold_none_recall=float((d[d.gold == "NONE"].pred == "NONE").mean()) if (d.gold == "NONE").any() else None,
                confusion={str(i): {str(j): int(v) for j, v in row.items()} for i, row in cm.iterrows()},
                by_band={str(i): dict(n=int(r.n), accuracy=float(r.accuracy)) for i, r in band.iterrows()},
                by_group_band={f"{g} | {b}": dict(n=int(r.n), accuracy=float(r.accuracy))
                               for (g, b), r in gband.iterrows()},
                by_lang={str(i): dict(n=int(r.n), accuracy=float(r.accuracy)) for i, r in lacc.iterrows()},
                by_lang_band={f"{g} | {b}": dict(n=int(r.n), accuracy=float(r.accuracy))
                              for (g, b), r in lband.iterrows()},
                by_lang_none_recall=lnone, by_lang_f1=lf1)
            print(f"{key}: matched {len(d)}, acc {res['matched'][key]['accuracy']:.3f}, "
                  f"pred NONE {res['matched'][key]['none_rate_pred']:.1%}", flush=True)
    res["lookup_routes"] = dict(routes)
    res["unmatched_top"] = unmatched.most_common(40)
    print(f"lookup routes (matched rows, new/new): {dict(routes)}", flush=True)
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    print(f"wrote {OUT}", flush=True)


if __name__ == "__main__":
    main()
