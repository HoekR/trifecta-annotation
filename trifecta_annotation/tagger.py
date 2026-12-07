"""Multi-layer BIO food tagger, the English Trifecta recipe without MaChAmp (plans/steps/ONE_TAGGER.md).

One shared encoder, one token-classification head per layer column (FOOD_ENTITY, FOOD_ATTRIBUTES, DESCRIPTOR,
COOKING_CREATION, PRESERVING, CURE, CURE__L1, ... as in the paper's layered conll). Loss = sum of the per-layer
cross-entropies on each word's first sub-token. MaChAmp's `seq_bio` multi-task set-up, in plain HF/torch so it runs
on MPS and takes any encoder (MacBERTh, GysBERT, XLM-R, mBERT, an adapted XLM-R).

Input/output: the paper's layered conll (token + one column per layer, blank line between sentences); predictions
are written in the same layout so the paper's `recompose_predictions` / `evaluate_cv` score them unchanged.
"""
from __future__ import annotations

import json
import math
import random
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import torch
from torch import nn
from transformers import AutoModel, AutoTokenizer, get_linear_schedule_with_warmup

Sentence = list[list[str]]  # rows of [token, layer1, layer2, ...]
UNANNOTATED = "-"  # a column this source never annotated (English gold: INGREDIENTS, INGESTION): no loss, not scored


def read_conll(path: Path) -> list[Sentence]:
    sents: list[Sentence] = []
    cur: Sentence = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            if cur:
                sents.append(cur)
                cur = []
            continue
        cur.append(line.split("\t"))
    if cur:
        sents.append(cur)
    return sents


def write_conll(path: Path, sents: Sequence[Sentence]) -> None:
    with Path(path).open("w", encoding="utf-8") as f:
        for s in sents:
            for row in s:
                f.write("\t".join(row) + "\n")
            f.write("\n")


def spans(tags: Sequence[str]) -> set[tuple[int, int, str]]:
    """Exact spans from a BIO sequence; an orphan I-X opens a span (as the paper's reader does)."""
    out, start, lab = set(), None, None
    for i, t in enumerate(list(tags) + ["O"]):
        if t.startswith("B-") or t == "O" or (t.startswith("I-") and t[2:] != lab):
            if start is not None:
                out.add((start, i, lab))
            start, lab = (i, t[2:]) if t != "O" else (None, None)
    return out


@dataclass
class TrainConfig:
    model_name: str
    epochs: int = 20
    batch_size: int = 16
    lr: float = 5e-5
    head_lr: float = 1e-3
    warmup: float = 0.1
    patience: int = 5
    max_length: int = 512
    seed: int = 42
    dropout: float = 0.1
    device: str | None = None  # None: mps > cuda > cpu; "cpu" for a dry run while another job holds the GPU


class MultiLayerTagger(nn.Module):
    def __init__(self, model_name: str, layer_labels: list[list[str]], dropout: float = 0.1):
        super().__init__()
        self.encoder = AutoModel.from_pretrained(model_name)
        h = self.encoder.config.hidden_size
        self.drop = nn.Dropout(dropout)
        self.heads = nn.ModuleList(nn.Linear(h, len(labs)) for labs in layer_labels)

    def forward(self, input_ids, attention_mask):
        x = self.drop(self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state)
        return [head(x) for head in self.heads]


def _free() -> None:
    """Hand cached accelerator memory back (MPS keeps it otherwise; the weekend run of 5 Dec died of that)."""
    import gc
    gc.collect()
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()
    elif torch.cuda.is_available():
        torch.cuda.empty_cache()


def _length_batches(lengths: Sequence[int], size: int) -> list[list[int]]:
    """Indices grouped by length, so a batch is padded to similar sentences, not to the corpus's longest."""
    order = sorted(range(len(lengths)), key=lengths.__getitem__)
    return [order[k:k + size] for k in range(0, len(order), size)]


def _device(name: str | None = None) -> torch.device:
    if name:
        return torch.device(name)
    return torch.device("mps" if torch.backends.mps.is_available() else
                        "cuda" if torch.cuda.is_available() else "cpu")


class Tagger:
    def __init__(self, cfg: TrainConfig, n_layers: int, layer_labels: list[list[str]] | None = None):
        self.cfg, self.n_layers = cfg, n_layers
        self.tok = AutoTokenizer.from_pretrained(cfg.model_name, add_prefix_space=True) \
            if "roberta" in cfg.model_name.lower() else AutoTokenizer.from_pretrained(cfg.model_name)
        self.layer_labels = layer_labels
        self.dev = _device(cfg.device)
        self.model: MultiLayerTagger | None = None

    # -- data
    def _labels_from(self, sents: Sequence[Sentence]) -> list[list[str]]:
        labs = [{"O"} for _ in range(self.n_layers)]
        for s in sents:
            for row in s:
                for j in range(self.n_layers):
                    if row[1 + j] != UNANNOTATED:
                        labs[j].add(row[1 + j])
        return [["O"] + sorted(x - {"O"}) for x in labs]

    def _encode(self, sents: Sequence[Sentence], with_labels: bool):
        words = [[r[0] for r in s] for s in sents]
        # pad_to_multiple_of: MPS compiles and caches a kernel per input shape; with length-grouped batches every batch
        # had its own length, the cache grew to ~40 GB and XLM-R died (5 Dec). Multiples of 64 keep the shapes few.
        enc = self.tok(words, is_split_into_words=True, truncation=True, max_length=self.cfg.max_length,
                       padding=True, pad_to_multiple_of=64, return_tensors="pt")
        first: list[list[int]] = []  # per sentence: sub-token index of each word's first piece (-1 if truncated)
        labels = torch.full((self.n_layers, *enc["input_ids"].shape), -100, dtype=torch.long)
        idx = [{l: i for i, l in enumerate(labs)} for labs in self.layer_labels]
        for b in range(len(sents)):
            wid = enc.word_ids(b)
            pos = [-1] * len(words[b])
            prev = None
            for t, w in enumerate(wid):
                if w is not None and w != prev:
                    pos[w] = t
                prev = w
            first.append(pos)
            if with_labels:
                for w, t in enumerate(pos):
                    if t < 0:
                        continue
                    for j in range(self.n_layers):
                        tag = sents[b][w][1 + j]
                        if tag != UNANNOTATED:
                            labels[j, b, t] = idx[j].get(tag, 0)
        return enc, labels, first

    # -- train / predict
    def fit(self, train: Sequence[Sentence], dev: Sequence[Sentence], log=print,
            weights: Sequence[float] | None = None) -> dict:
        """weights: one loss weight per training sentence (bronze < 1); None = all 1."""
        cfg = self.cfg
        random.seed(cfg.seed)
        torch.manual_seed(cfg.seed)
        if self.layer_labels is None:
            self.layer_labels = self._labels_from(train)
        self.model = MultiLayerTagger(cfg.model_name, self.layer_labels, cfg.dropout).to(self.dev)
        enc_params = [p for n, p in self.model.named_parameters() if n.startswith("encoder.")]
        head_params = [p for n, p in self.model.named_parameters() if not n.startswith("encoder.")]
        opt = torch.optim.AdamW([{"params": enc_params, "lr": cfg.lr}, {"params": head_params, "lr": cfg.head_lr}],
                                weight_decay=0.01)
        steps = math.ceil(len(train) / cfg.batch_size) * cfg.epochs
        sched = get_linear_schedule_with_warmup(opt, int(cfg.warmup * steps), steps)
        lossf = nn.CrossEntropyLoss(ignore_index=-100, reduction="none")
        w_all = torch.tensor(list(weights) if weights is not None else [1.0] * len(train))
        best, best_state, bad, hist = -1.0, None, 0, []
        batches = _length_batches([len(s) for s in train], cfg.batch_size)
        for ep in range(1, cfg.epochs + 1):
            self.model.train()
            random.shuffle(batches)
            t0, tot = time.time(), 0.0
            for ix in batches:
                batch = [train[i] for i in ix]
                enc, labels, _ = self._encode(batch, True)
                logits = self.model(enc["input_ids"].to(self.dev), enc["attention_mask"].to(self.dev))
                # per-token loss weighted by its sentence's weight; mean over labelled tokens per layer (as before
                # when all weights are 1)
                w = w_all[ix].to(self.dev)[:, None].expand(labels.shape[1:]).reshape(-1)
                loss = 0.0
                for j, lg in enumerate(logits):
                    lab = labels[j].reshape(-1).to(self.dev)
                    n = (lab != -100).sum()
                    if n:
                        loss = loss + (lossf(lg.reshape(-1, lg.shape[-1]), lab) * w).sum() / n
                if not torch.is_tensor(loss):  # no labelled token in any layer
                    continue
                opt.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.model.parameters(), 1.0)
                opt.step()
                sched.step()
                tot += loss.item()
                del logits, loss
            _free()
            f1 = self.score(dev, self.predict(dev))["micro_f1"]
            hist.append(dict(epoch=ep, loss=tot, dev_micro_f1=f1, secs=round(time.time() - t0, 1)))
            log(f"    epoch {ep:2d}  loss {tot:8.2f}  dev micro-F1 {f1:.4f}  ({time.time() - t0:.0f}s)")
            if f1 > best:
                best, bad = f1, 0
                best_state = {k: v.detach().to("cpu").clone() for k, v in self.model.state_dict().items()}
            else:
                bad += 1
                if bad >= cfg.patience:
                    log(f"    early stop (best dev {best:.4f})")
                    break
        if best_state is not None:
            self.model.load_state_dict(best_state)
        _free()
        return dict(best_dev_micro_f1=best, history=hist)

    @torch.no_grad()
    def predict(self, sents: Sequence[Sentence], batch_size: int = 16) -> list[Sentence]:
        assert self.model is not None
        self.model.eval()
        out: list[Sentence | None] = [None] * len(sents)
        for ix in _length_batches([len(s) for s in sents], batch_size):
            batch = [sents[i] for i in ix]
            enc, _, first = self._encode(batch, False)
            logits = self.model(enc["input_ids"].to(self.dev), enc["attention_mask"].to(self.dev))
            pred = [lg.argmax(-1).cpu() for lg in logits]
            for b, s in enumerate(batch):
                rows = []
                for w, row in enumerate(s):
                    t = first[b][w]
                    tags = [self.layer_labels[j][int(pred[j][b, t])] if t >= 0 else "O" for j in range(self.n_layers)]
                    rows.append([row[0], *tags])
                out[ix[b]] = rows
            del logits, pred
        _free()
        return out  # type: ignore[return-value]

    def score(self, gold: Sequence[Sentence], pred: Sequence[Sentence]) -> dict:
        tp = fp = fn = 0
        for g, p in zip(gold, pred):
            for j in range(self.n_layers):
                if g and g[0][1 + j] == UNANNOTATED:
                    continue
                gs, ps = spans([r[1 + j] for r in g]), spans([r[1 + j] for r in p])
                tp, fp, fn = tp + len(gs & ps), fp + len(ps - gs), fn + len(gs - ps)
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        return dict(micro_f1=2 * pr * rc / (pr + rc) if pr + rc else 0.0, p=pr, r=rc, tp=tp, fp=fp, fn=fn)

    def save(self, d: Path) -> None:
        d.mkdir(parents=True, exist_ok=True)
        torch.save(self.model.state_dict(), d / "tagger.pt")
        (d / "tagger.json").write_text(json.dumps(dict(config=asdict(self.cfg), n_layers=self.n_layers,
                                                       layer_labels=self.layer_labels), indent=1))

    @classmethod
    def load(cls, d: Path, device: str | None = None) -> "Tagger":
        """A tagger saved with save(); device overrides the saved one (e.g. "cpu" while the GPU is busy)."""
        meta = json.loads((Path(d) / "tagger.json").read_text())
        cfg = TrainConfig(**{**meta["config"], "device": device or meta["config"].get("device")})
        tg = cls(cfg, meta["n_layers"], meta["layer_labels"])
        tg.model = MultiLayerTagger(cfg.model_name, tg.layer_labels, cfg.dropout)
        tg.model.load_state_dict(torch.load(Path(d) / "tagger.pt", map_location="cpu"))
        tg.model.to(tg.dev)
        return tg
