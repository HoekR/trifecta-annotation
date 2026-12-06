"""K-fold CV of the multi-layer BIO tagger on the paper's folds, scored with the paper's own evaluate_cv
(plans/steps/ONE_TAGGER.md, step 0 and 3).

Per run: copies the fold files (train/dev/test conll, test.bio.tsv, folds.json) from `--folds-logical` into
scratch `one_tagger/<cv-name>/<run>/` (the paper's folds stay untouched), trains `trifecta_annotation.tagger` per
fold, writes pred.conll, recomposes it to pred.bio.tsv with the paper's `recompose_predictions`, then runs the
paper's `evaluate_cv.py` -> cv_summary.tsv. Resumable: a fold with pred.bio.tsv is skipped.

Run: env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/tagger_cv.py --run macberth --model emanjavacas/MacBERTh
     (--limit 50 --epochs 2 --folds 1 for a dry run)
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

from trifecta_annotation.tagger import Tagger, _free, TrainConfig, read_conll, write_conll  # noqa: E402

FOLD_FILES = ("train.conll", "dev.conll", "test.conll", "test.bio.tsv")


def log(msg: str) -> None:
    print(f"{time.strftime('%a %H:%M:%S')} {msg}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="run name, e.g. macberth")
    ap.add_argument("--model", required=True, help="HF model name or local path")
    ap.add_argument("--folds-logical", default="paper_folds_en")
    ap.add_argument("--cv-name", default="cv5_en")
    ap.add_argument("--folds", type=int, nargs="*")
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--limit", type=int, help="dry run: first N train sentences per fold")
    ap.add_argument("--save-models", action="store_true")
    args = ap.parse_args()

    src = Path(resolve(args.folds_logical))
    paper = Path(resolve("paper_machamp_cv"))
    sys.path.insert(0, str(paper))
    from recompose_predictions import recompose  # noqa: E402

    out = Path(resolve("one_tagger")) / args.cv_name / args.run
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / "folds.json", out / "folds.json")
    meta = json.loads((src / "folds.json").read_text())
    n_layers = len(meta["columns"])
    folds = args.folds or list(range(1, int(meta["k"]) + 1))
    cfg = TrainConfig(model_name=args.model, epochs=args.epochs, lr=args.lr, batch_size=args.batch_size)
    log(f"run {args.run}: model {args.model}, {n_layers} layers, folds {folds}, out {out}")
    results = {}
    for k in folds:
        fd = out / f"fold_{k}"
        fd.mkdir(exist_ok=True)
        for f in FOLD_FILES:
            if not (fd / f).exists():
                shutil.copy2(src / f"fold_{k}" / f, fd / f)
        if (fd / "pred.bio.tsv").exists() and not args.limit:
            log(f"fold {k}: pred.bio.tsv exists, skipped")
            continue
        train, dev, test = (read_conll(fd / f"{s}.conll") for s in ("train", "dev", "test"))
        if args.limit:
            train = train[: args.limit]
        log(f"fold {k}: train {len(train)}, dev {len(dev)}, test {len(test)} sentences")
        t0 = time.time()
        tg = Tagger(cfg, n_layers)
        fit = tg.fit(train, dev, log=log)
        pred = tg.predict(test)
        write_conll(fd / "pred.conll", pred)
        recompose(out, fd / "pred.conll", fd / "pred.bio.tsv", gold=fd / "test.conll")
        sc = tg.score(test, pred)
        results[k] = dict(fit=fit, test_layered_micro=sc, minutes=round((time.time() - t0) / 60, 1))
        log(f"fold {k}: test micro-F1 (layered) {sc['micro_f1']:.4f}, {results[k]['minutes']} min")
        (fd / "run.json").write_text(json.dumps(dict(model=args.model, config=vars(args), **results[k]), indent=1))
        if args.save_models:
            tg.save(Path(resolve("one_tagger")) / "models" / args.cv_name / args.run / f"fold_{k}")
        del tg
        _free()
    if all((out / f"fold_{k}" / "pred.bio.tsv").exists() for k in range(1, int(meta["k"]) + 1)):
        subprocess.run([sys.executable, str(paper / "evaluate_cv.py"), "--folds-dir", str(out)], check=True)
        log(f"evaluate_cv done: {out / 'cv_summary.tsv'}")
    else:
        log("not all folds predicted yet: evaluate_cv skipped")


if __name__ == "__main__":
    main()
