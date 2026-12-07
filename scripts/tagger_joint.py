"""Step 3 of plans/steps/ONE_TAGGER.md: train the multi-layer BIO tagger on any mix of the joint data and score it on
English and Dutch in one go.

Data: scratch `one_tagger/data/joint.bio.tsv` + `sentences.jsonl` (scripts/build_joint_bio.py). Layers = the paper's
seven (6 columns + CURE__L1) + INGREDIENTS + INGESTION; other nested levels (rare, mostly DeepL) are dropped, as in
the paper. "-" = column never annotated by that source: no loss, not scored.

Folds (k = 1..5, Rik's gate decisions of 6 Dec):
- English: the paper's folds (folds.json `splits`, by gold_index), so English scores compare with step 0. Also written
  in the paper's layout and scored with the paper's recompose + evaluate_cv (`en_paper/cv_summary.tsv`).
- Dutch: per document, 5 contiguous blocks; block k = test, the sentence on each side of it is dropped from training
  (gap). Dutch dev (early stopping only) = every 10th remaining Dutch gold sentence.
- Bronze (en_bronze, nl_deepl): training only, loss weight --bronze-weight. Leakage rule: nl_deepl rows translated
  from a gold_final sentence in fold k's English test or dev are left out of fold k's training.
- Dev = the dev sets of the languages that have gold in --sources (an English-only model is not tuned on Dutch).
- Test = always both languages: an English-only model gets a zero-shot Dutch score and vice versa.
Not here: the outside test on the cascade gold (step 4, yardstick 1; needs a model trained on all Dutch: --final).

Run: env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/tagger_joint.py --run xlmr_dapt__joint \\
         --model dapt:xlmr_base --sources en_gold en_bronze nl_gold nl_deepl
     dry run: --limit 60 --epochs 1 --folds 1 --device cpu
     --final: train on all gold + bronze (no test), save the model for step 4.
Output: scratch `one_tagger/joint_cv/<run>/` (fold_k/{run.json, pred_*.tsv}, summary.json, en_paper/).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

from trifecta_annotation.tagger import UNANNOTATED, Tagger, TrainConfig, _free, spans, write_conll  # noqa: E402

LAYERS = [("FOOD_ENTITY", 0), ("FOOD_ATTRIBUTES", 0), ("DESCRIPTOR", 0), ("COOKING_CREATION", 0), ("PRESERVING", 0),
          ("CURE", 0), ("CURE", 1), ("INGREDIENTS", 0), ("INGESTION", 0)]
PAPER_LAYERS = 7  # the first seven are the paper's conll layout
LAYER_NAMES = [c if lv == 0 else f"{c}__L{lv}" for c, lv in LAYERS]
SOURCES = ("en_gold", "en_bronze", "nl_gold", "nl_deepl", "nl_preservare")
# extra sources outside joint.bio.tsv: name -> (bio.tsv, jsonl) under one_tagger/ (scripts/preservare_silver.py)
EXTRA = {"nl_preservare": ("data_silver/preservare.bio.tsv", "data_silver/preservare.jsonl")}
K = 5


def log(msg: str) -> None:
    print(f"{time.strftime('%a %H:%M:%S')} {msg}", flush=True)


def load(tsv: Path, jsonl: Path) -> tuple[list[list[list[str]]], list[dict], Counter]:
    """joint.bio.tsv -> sentences in the tagger's layout (token + one tag per LAYERS entry) + metadata."""
    meta = [json.loads(x) for x in jsonl.read_text().splitlines()]
    lines = tsv.read_text(encoding="utf-8").split("\n")
    cols = lines[0].split("\t")[1:]
    ci = [cols.index(c) for c, _ in LAYERS]
    keep = {(c, lv) for c, lv in LAYERS}
    dropped: Counter = Counter()
    sents, cur = [], []
    for line in lines[1:] + [""]:
        if line.strip():
            cur.append(line.split("\t"))
            continue
        if not cur:
            continue
        rows = []
        for r in cur:
            row = [r[0]]
            for (c, lv), j in zip(LAYERS, ci):
                cell = r[1 + j]
                if cell == UNANNOTATED:
                    row.append(UNANNOTATED)
                    continue
                parts = cell.split("|")
                row.append(parts[lv] if lv < len(parts) else "O")
            for j, cell in enumerate(r[1:]):
                for lv, t in enumerate(cell.split("|")):
                    if t.startswith("B-") and (cols[j], lv) not in keep:
                        dropped[f"{cols[j]}__L{lv}"] += 1
            rows.append(row)
        sents.append(rows)
        cur = []
    assert len(sents) == len(meta), (len(sents), len(meta))
    return sents, meta, dropped


def dutch_blocks(meta: list[dict]) -> tuple[dict[int, int], set[int]]:
    """Dutch gold: sentence index -> block 1..K (contiguous per document) and the gap sentences per block edge."""
    by_doc = defaultdict(list)
    for i, m in enumerate(meta):
        if m["source"] == "nl_gold":
            by_doc[m["doc"]].append(i)
    block = {}
    for doc, ix in by_doc.items():  # sentences.jsonl keeps document order
        n = len(ix)
        for p, i in enumerate(ix):
            block[i] = 1 + p * K // n
    edges = {}  # index -> blocks it borders (a neighbour of block b that is not in b)
    for doc, ix in by_doc.items():
        for a, b in zip(ix, ix[1:]):
            if block[a] != block[b]:
                edges.setdefault(a, set()).add(block[b])
                edges.setdefault(b, set()).add(block[a])
    return block, edges


def split(k: int, meta, paper, block, edges, sources: set[str]) -> dict[str, list[int]]:
    sp = paper["splits"][k - 1]
    en_test, en_dev = set(sp["test"]), set(sp["dev"])
    out = defaultdict(list)
    nl_train = []
    for i, m in enumerate(meta):
        src = m["source"]
        if src == "en_gold":
            g = m["gold_index"]
            role = "test_en" if g in en_test else "dev_en" if g in en_dev else "train"
            if role != "train" or src in sources:
                out[role].append(i)
        elif src == "nl_gold":
            if block[i] == k:
                out["test_nl"].append(i)
            elif k in edges.get(i, ()):
                out["gap_nl"].append(i)
            elif src in sources:
                nl_train.append(i)
        elif src in sources:  # bronze
            if src == "nl_deepl" and m.get("gold_index") in en_test | en_dev:
                out["leak_dropped"].append(i)
            else:
                out["train"].append(i)
    for p, i in enumerate(nl_train):
        out["dev_nl" if p % 10 == 9 else "train"].append(i)
    return out


def scores(tg: Tagger, gold, pred) -> dict:
    out = dict(all=tg.score(gold, pred))
    for j, name in enumerate(LAYER_NAMES):
        tp = fp = fn = 0
        for g, p in zip(gold, pred):
            if g and g[0][1 + j] == UNANNOTATED:
                continue
            gs, ps = spans([r[1 + j] for r in g]), spans([r[1 + j] for r in p])
            tp, fp, fn = tp + len(gs & ps), fp + len(ps - gs), fn + len(gs - ps)
        pr, rc = (tp / (tp + fp) if tp + fp else 0.0), (tp / (tp + fn) if tp + fn else 0.0)
        out[name] = dict(f1=round(2 * pr * rc / (pr + rc), 4) if pr + rc else 0.0, tp=tp, fp=fp, fn=fn)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("--model", required=True, help="HF name, local path, or dapt:<run> (e.g. dapt:xlmr_base)")
    ap.add_argument("--sources", nargs="+", choices=SOURCES, required=True)
    ap.add_argument("--bronze-weight", type=float, default=0.5)
    ap.add_argument("--folds", type=int, nargs="*")
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--device", help="cpu for a dry run while the GPU is busy")
    ap.add_argument("--limit", type=int, help="dry run: first N training sentences per fold")
    ap.add_argument("--final", action="store_true", help="train on everything in --sources, save the model")
    args = ap.parse_args()
    sources = set(args.sources)

    root = Path(resolve("one_tagger"))
    if args.model.startswith("dapt:"):  # an adapted model from scripts/dapt_xlmr.py, by run name
        args.model = str(root / "dapt" / args.model[5:] / "final")
    sents, meta, dropped = load(root / "data" / "joint.bio.tsv", root / "data" / "sentences.jsonl")
    for src in sorted(sources & set(EXTRA)):  # appended after the joint data: indices of the rest stay the same
        s2, m2, _ = load(root / EXTRA[src][0], root / EXTRA[src][1])
        sents, meta = sents + s2, meta + m2
    paper_dir = Path(resolve("paper_folds_en"))
    paper = json.loads((paper_dir / "folds.json").read_text())
    if isinstance(paper["splits"], str):
        raise SystemExit("folds.json splits not a list")
    block, edges = dutch_blocks(meta)
    out = root / "joint_cv" / args.run
    out.mkdir(parents=True, exist_ok=True)
    cfg = TrainConfig(model_name=args.model, epochs=args.epochs, lr=args.lr, batch_size=args.batch_size,
                      device=args.device)
    wt = {s: (1.0 if s.endswith("gold") else args.bronze_weight) for s in SOURCES}
    log(f"run {args.run}: {args.model}; sources {sorted(sources)}; bronze weight {args.bronze_weight}; "
        f"{len(sents)} sentences; nested spans dropped {dict(dropped)}")
    (out / "config.json").write_text(json.dumps(dict(vars(args), layers=LAYER_NAMES, dropped=dropped), indent=1))

    if args.final:
        train = [i for i, m in enumerate(meta) if m["source"] in sources]
        dev = [i for i in train if meta[i]["source"].endswith("gold")][9::10]
        train = [i for i in train if i not in set(dev)]
        tg = Tagger(cfg, len(LAYERS))
        tg.fit([sents[i] for i in train], [sents[i] for i in dev], log=log,
               weights=[wt[meta[i]["source"]] for i in train])
        tg.save(root / "models" / "joint" / args.run)
        log(f"saved: {root / 'models' / 'joint' / args.run}")
        return

    folds = args.folds or list(range(1, K + 1))
    langs = {s[:2] for s in sources if s.endswith("gold")} or {s[:2] for s in sources}
    for k in folds:
        fd = out / f"fold_{k}"
        fd.mkdir(exist_ok=True)
        if (fd / "run.json").exists() and not args.limit:
            log(f"fold {k}: done, skipped")
            continue
        sp = split(k, meta, paper, block, edges, sources)
        train = sp["train"][: args.limit] if args.limit else sp["train"]
        dev = [i for lang in sorted(langs) for i in sp[f"dev_{lang}"]]
        log(f"fold {k}: train {len(train)} ({dict(Counter(meta[i]['source'] for i in train))}), dev {len(dev)}, "
            f"test en {len(sp['test_en'])} / nl {len(sp['test_nl'])}; gap {len(sp['gap_nl'])}, "
            f"leakage-dropped {len(sp['leak_dropped'])}")
        t0 = time.time()
        tg = Tagger(cfg, len(LAYERS))
        fit = tg.fit([sents[i] for i in train], [sents[i] for i in dev], log=log,
                     weights=[wt[meta[i]["source"]] for i in train])
        res = dict(fit=fit, n=dict(train=len(train), dev=len(dev)))
        for lang in ("en", "nl"):
            ix = sp[f"test_{lang}"]
            gold = [sents[i] for i in ix]
            pred = tg.predict(gold)
            res[f"test_{lang}"] = scores(tg, gold, pred)
            write_conll(fd / f"pred_{lang}.tsv", pred)
            write_conll(fd / f"gold_{lang}.tsv", gold)
            if lang == "en":  # paper layout, in the paper's test order, for its own scorer
                order = {meta[i]["gold_index"]: p for p, i in zip(pred, ix)}
                write_conll(fd / "pred.conll", [[r[: 1 + PAPER_LAYERS] for r in order[g]]
                                                for g in paper["splits"][k - 1]["test"]])
        res["minutes"] = round((time.time() - t0) / 60, 1)
        log(f"fold {k}: micro-F1 en {res['test_en']['all']['micro_f1']:.4f}, "
            f"nl {res['test_nl']['all']['micro_f1']:.4f} ({res['minutes']} min)")
        # also for a dry run (its own --run name), so the summary and the paper scorer get exercised
        (fd / "run.json").write_text(json.dumps(dict(model=args.model, sources=sorted(sources), **res), indent=1))
        del tg
        _free()

    done = [k for k in range(1, K + 1) if (out / f"fold_{k}" / "run.json").exists()]
    if not done:
        return
    runs = [json.loads((out / f"fold_{k}" / "run.json").read_text()) for k in done]
    summ = {lang: {name: round(sum(r[f"test_{lang}"][name]["f1" if name != "all" else "micro_f1"] for r in runs)
                               / len(runs), 4) for name in ["all", *LAYER_NAMES]} for lang in ("en", "nl")}
    (out / "summary.json").write_text(json.dumps(dict(folds=done, mean=summ), indent=1))
    log(f"mean over folds {done}: en {summ['en']['all']}, nl {summ['nl']['all']}")
    if len(done) == K:  # the paper's own scorer on the English test folds
        ep = out / "en_paper"
        sys.path.insert(0, str(Path(resolve("paper_machamp_cv"))))
        from recompose_predictions import recompose  # noqa: E402
        ep.mkdir(exist_ok=True)
        shutil.copy2(paper_dir / "folds.json", ep / "folds.json")
        for k in range(1, K + 1):
            d = ep / f"fold_{k}"
            d.mkdir(exist_ok=True)
            for f in ("test.conll", "test.bio.tsv"):
                shutil.copy2(paper_dir / f"fold_{k}" / f, d / f)
            shutil.copy2(out / f"fold_{k}" / "pred.conll", d / "pred.conll")
            recompose(ep, d / "pred.conll", d / "pred.bio.tsv", gold=d / "test.conll")
        subprocess.run([sys.executable, str(Path(resolve("paper_machamp_cv")) / "evaluate_cv.py"),
                        "--folds-dir", str(ep)], check=True)
        log(f"paper scorer: {ep / 'cv_summary.tsv'}")


if __name__ == "__main__":
    main()
