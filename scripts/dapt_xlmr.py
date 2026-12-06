"""Continued MLM pretraining of XLM-R on historical Dutch + English (plans/steps/ONE_TAGGER.md, step 2).

Data: scratch `dapt_corpus/{nl,en}/train.txt` (scripts/dapt_corpus.py), packed into fixed blocks of --block tokens
(one shape: MPS caches a kernel per shape, see the 5 Dec out-of-memory runs). Languages are interleaved 1:1 by
sampling the larger side down to the smaller. Standard 15% masking (80/10/10). The 250k-word output layer is
applied only at masked positions: a full logits tensor would cost batch × block × 250k floats (~8 GB at 32 × 256).

Held-out MLM loss per language (fixed masks) before training, every --eval-every steps and at the end: it must drop
on both languages. Checkpoints every --save-every steps; a rerun resumes. Flushed progress lines + macOS
notifications (scripts/run_progress.notify).
Run:  env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/dapt_xlmr.py --speed-test   # 50 steps, estimate
      env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/dapt_xlmr.py                # full run, resumable
Output: scratch `one_tagger/dapt/xlmr_base/` (checkpoint/, final/, log.jsonl).
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForMaskedLM, AutoTokenizer, get_linear_schedule_with_warmup

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_io import resolve  # noqa: E402
from run_progress import notify  # noqa: E402


def log(msg: str) -> None:
    print(f"{time.strftime('%a %H:%M:%S')} {msg}", flush=True)


def blocks(path: Path, tok, size: int, cache: Path) -> np.ndarray:
    """Token ids of a text file packed into rows of `size - 2` + <s> … </s>; cached as .npy."""
    if cache.exists():
        return np.load(cache)
    ids: list[int] = []
    with path.open(encoding="utf-8") as f:
        batch = []
        for line in f:
            batch.append(line.strip())
            if len(batch) == 2000:
                for x in tok(batch, add_special_tokens=False)["input_ids"]:
                    ids.extend(x + [tok.sep_token_id])
                batch = []
        if batch:
            for x in tok(batch, add_special_tokens=False)["input_ids"]:
                ids.extend(x + [tok.sep_token_id])
    n = size - 2
    k = len(ids) // n
    arr = np.array(ids[: k * n], dtype=np.int32).reshape(k, n)
    arr = np.concatenate([np.full((k, 1), tok.cls_token_id, np.int32), arr,
                          np.full((k, 1), tok.sep_token_id, np.int32)], axis=1)
    np.save(cache, arr)
    return arr


def mask(x: torch.Tensor, tok, gen: torch.Generator, p: float = 0.15) -> tuple[torch.Tensor, torch.Tensor]:
    """BERT masking: of the chosen 15%, 80% <mask>, 10% random, 10% kept. Returns (inputs, labels with -100)."""
    labels = x.clone()
    special = (x == tok.cls_token_id) | (x == tok.sep_token_id) | (x == tok.pad_token_id)
    chosen = (torch.rand(x.shape, generator=gen) < p) & ~special
    labels[~chosen] = -100
    inp = x.clone()
    r = torch.rand(x.shape, generator=gen)
    inp[chosen & (r < 0.8)] = tok.mask_token_id
    rnd = chosen & (r >= 0.8) & (r < 0.9)
    inp[rnd] = torch.randint(len(tok), x.shape, generator=gen)[rnd]
    return inp, labels


def mlm_loss(model, inp: torch.Tensor, labels: torch.Tensor) -> torch.Tensor:
    """Loss on masked positions only: the 250k-word head is applied to those hidden states alone."""
    h = model.roberta(input_ids=inp).last_hidden_state
    sel = labels != -100
    logits = model.lm_head(h[sel])
    return torch.nn.functional.cross_entropy(logits, labels[sel])


@torch.no_grad()
def heldout(model, data: dict[str, torch.Tensor], tok, dev, bs: int) -> dict[str, float]:
    model.eval()
    out = {}
    for lang, x in data.items():
        gen = torch.Generator().manual_seed(123)  # same masks every evaluation
        tot, n = 0.0, 0
        for k in range(0, len(x), bs):
            inp, lab = mask(x[k:k + bs], tok, gen)
            tot += float(mlm_loss(model, inp.to(dev), lab.to(dev))) * len(inp)
            n += len(inp)
        out[lang] = round(tot / max(1, n), 4)
    model.train()
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="xlm-roberta-base")
    ap.add_argument("--run", default="xlmr_base")
    ap.add_argument("--block", type=int, default=256)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--warmup", type=float, default=0.06)
    ap.add_argument("--heldout-blocks", type=int, default=400, help="per language")
    ap.add_argument("--eval-every", type=int, default=1000)
    ap.add_argument("--save-every", type=int, default=500)
    ap.add_argument("--speed-test", action="store_true", help="50 steps, then print the estimate and stop")
    args = ap.parse_args()

    corpus = Path(resolve("dapt_corpus"))
    out = Path(resolve("one_tagger")) / "dapt" / args.run
    out.mkdir(parents=True, exist_ok=True)
    dev = torch.device("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu")
    tok = AutoTokenizer.from_pretrained(args.model)
    train, hold = {}, {}
    for lang in ("nl", "en"):
        log(f"packing {lang} …")
        train[lang] = blocks(corpus / lang / "train.txt", tok, args.block, corpus / lang / f"train_{args.block}.npy")
        h = blocks(corpus / lang / "heldout.txt", tok, args.block, corpus / lang / f"heldout_{args.block}.npy")
        pick = np.random.default_rng(7).choice(len(h), min(args.heldout_blocks, len(h)), replace=False)
        hold[lang] = torch.from_numpy(h[np.sort(pick)].astype(np.int64))  # sampled: the file runs source by source
        log(f"{lang}: {len(train[lang]):,} train blocks ({len(train[lang]) * args.block / 1e6:.1f}M tokens), "
            f"{len(hold[lang])} held-out blocks")
    n = min(len(train["nl"]), len(train["en"]))  # 1:1 languages: the larger side is sampled down
    rng = np.random.default_rng(42)
    order = [(lang, int(i)) for lang in ("nl", "en") for i in rng.choice(len(train[lang]), n, replace=False)]
    rng.shuffle(order)
    steps = len(order) // args.batch
    log(f"{len(order):,} blocks ({len(order) * args.block / 1e6:.1f}M tokens), {steps:,} steps of {args.batch}")

    ckpt = out / "checkpoint"
    model = AutoModelForMaskedLM.from_pretrained(ckpt if (ckpt / "config.json").exists() else args.model).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    sched = get_linear_schedule_with_warmup(opt, int(args.warmup * steps), steps)
    step = 0
    if (ckpt / "state.pt").exists():
        st = torch.load(ckpt / "state.pt", map_location="cpu")
        opt.load_state_dict(st["opt"])
        sched.load_state_dict(st["sched"])
        step = st["step"]
        log(f"resumed at step {step}")
    logf = (out / "log.jsonl").open("a")
    if step == 0 and not args.speed_test:
        before = heldout(model, hold, tok, dev, args.batch)
        log(f"held-out MLM loss before: {before}")
        logf.write(json.dumps(dict(step=0, heldout=before)) + "\n")
        logf.flush()
        notify("DAPT XLM-R", f"started: {steps} steps; held-out loss {before}")
    gen = torch.Generator().manual_seed(1000 + step)
    model.train()
    t0, run_loss, t_start = time.time(), 0.0, time.time()
    last = steps if not args.speed_test else min(steps, step + 50)
    while step < last:
        ix = order[step * args.batch:(step + 1) * args.batch]
        x = torch.from_numpy(np.stack([train[lang][i] for lang, i in ix]).astype(np.int64))
        inp, lab = mask(x, tok, gen)
        loss = mlm_loss(model, inp.to(dev), lab.to(dev))
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sched.step()
        step += 1
        run_loss += loss.item()
        if step % 50 == 0:
            rate = 50 * args.batch * args.block / (time.time() - t0)
            eta = (steps - step) * args.batch * args.block / rate / 3600
            log(f"step {step:,}/{steps:,}  loss {run_loss / 50:.3f}  {rate:,.0f} tok/s  ETA {eta:.1f} h")
            logf.write(json.dumps(dict(step=step, loss=round(run_loss / 50, 4), tok_s=round(rate))) + "\n")
            logf.flush()
            t0, run_loss = time.time(), 0.0
            if torch.backends.mps.is_available():
                torch.mps.empty_cache()
        if args.speed_test:
            continue
        if step % args.save_every == 0 or step == steps:
            model.save_pretrained(ckpt)
            torch.save(dict(opt=opt.state_dict(), sched=sched.state_dict(), step=step), ckpt / "state.pt")
        if step % args.eval_every == 0 or step == steps:
            h = heldout(model, hold, tok, dev, args.batch)
            log(f"held-out MLM loss at step {step:,}: {h}")
            logf.write(json.dumps(dict(step=step, heldout=h)) + "\n")
            logf.flush()
            notify("DAPT XLM-R", f"step {step:,}/{steps:,}: held-out loss {h}")
    if args.speed_test:
        secs = time.time() - t_start
        rate = 50 * args.batch * args.block / secs
        log(f"speed test: {rate:,.0f} tok/s → full run of {len(order) * args.block / 1e6:.1f}M tokens "
            f"≈ {len(order) * args.block / rate / 3600:.1f} h (plus held-out evaluations)")
        return
    model.save_pretrained(out / "final")
    tok.save_pretrained(out / "final")
    notify("DAPT XLM-R", "finished")
    log(f"done: {out / 'final'}")


if __name__ == "__main__":
    main()
