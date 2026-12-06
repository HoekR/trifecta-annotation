"""Align Stedman's *Narrative … Surinam* (English 1796) with its Dutch translation *Reize naar Surinamen* (1799–1800):
chapter by number, then sentence by LaBSE similarity (plans/steps/TWO_SIDED_VOCAB.md § Parallel texts).

Chapters: English "CHAP. I." … "CHAP. XXX." in Gutenberg #65715 + #69441; Dutch "EERSTE HOOFTSTUK." … in #8096–8099
(the Roman-numeral HOOFTSTUK lines are the tables of contents). Sentences: dynamic programming over LaBSE cosine
similarity with 1-1, 1-2, 2-1 beads and skips (bertalign-style; a merged pair is the normalised sum of its embeddings).
Output: scratch `parallel_texts/stedman/aligned.tsv` (chapter, bead, score, en, nl) and stats.json.
Run: env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/parallel_stedman.py
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

EN_FILES = ["pg65715.txt", "pg69441.txt"]
NL_FILES = ["pg8096.txt", "pg8097.txt", "pg8098.txt", "pg8099.txt"]
EN_CHAP = re.compile(r"^\s*CHAP\. [IVXL]+\.?\s*$")
NL_CHAP = re.compile(r"^\s*[A-Z][A-Z\-]+STE HOOFTSTUK\.?\s*$|^\s*[A-Z][A-Z\-]+DE HOOFTSTUK\.?\s*$")
SKIP_COST = 0.3  # a skipped sentence costs this much similarity; below it a pairing is not worth making


def body(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith("*** START OF")), -1) + 1
    end = next((i for i, l in enumerate(lines) if l.startswith("*** END OF")), len(lines))
    return lines[start:end]


NL_STOP = re.compile(r"^\s*AANHANGZEL TOT DE REIZE")  # the translator's appendix in part 4, with its own chapters


def chapters(files: list[Path], pat: re.Pattern, stop: re.Pattern | None = None) -> list[str]:
    out: list[list[str]] = []
    for f in files:
        cur = None
        for line in body(f):
            if stop is not None and stop.match(line):
                return ["\n".join(c) for c in out]
            if pat.match(line):
                cur = []
                out.append(cur)
            elif cur is not None:
                cur.append(line)
    return ["\n".join(c) for c in out]


def sentences(text: str) -> list[str]:
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
    out = []
    for p in paras:
        if len(p) < 3 or p.startswith("[Illustration"):
            continue
        out.extend(s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'(])", p) if len(s.strip()) > 2)
    return out


class Labse:
    def __init__(self) -> None:
        name = "sentence-transformers/LaBSE"
        self.tok = AutoTokenizer.from_pretrained(name)
        self.model = AutoModel.from_pretrained(name).eval()
        self.dev = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
        self.model.to(self.dev)

    @torch.no_grad()
    def __call__(self, texts: list[str]) -> np.ndarray:
        vecs = []
        for k in range(0, len(texts), 32):
            enc = self.tok(texts[k:k + 32], padding=True, truncation=True, max_length=256, return_tensors="pt").to(self.dev)
            v = self.model(**enc).pooler_output
            vecs.append(torch.nn.functional.normalize(v, dim=-1).cpu().numpy())
        return np.vstack(vecs) if vecs else np.zeros((0, 768))


def align(E: np.ndarray, N: np.ndarray) -> list[tuple[list[int], list[int], float]]:
    """Max-similarity path; beads 1-1, 1-2, 2-1 score their cosine, a skip costs SKIP_COST."""
    n, m = len(E), len(N)
    sim = E @ N.T

    def merged(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        v = a + b
        return v / np.linalg.norm(v)

    score = np.full((n + 1, m + 1), -np.inf)
    back: dict[tuple[int, int], tuple[int, int, float]] = {}
    score[0, 0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if i == j == 0:
                continue
            cands = []
            if i and j:
                cands.append((score[i - 1, j - 1] + sim[i - 1, j - 1], 1, 1, sim[i - 1, j - 1]))
            if i and j >= 2:
                s = float(E[i - 1] @ merged(N[j - 2], N[j - 1]))
                cands.append((score[i - 1, j - 2] + 2 * s, 1, 2, s))
            if i >= 2 and j:
                s = float(merged(E[i - 2], E[i - 1]) @ N[j - 1])
                cands.append((score[i - 2, j - 1] + 2 * s, 2, 1, s))
            if i:
                cands.append((score[i - 1, j] - SKIP_COST, 1, 0, 0.0))
            if j:
                cands.append((score[i, j - 1] - SKIP_COST, 0, 1, 0.0))
            best = max(cands, key=lambda c: c[0])
            score[i, j] = best[0]
            back[(i, j)] = best[1:]
    out, i, j = [], n, m
    while i or j:
        di, dj, s = back[(i, j)]
        out.append((list(range(i - di, i)), list(range(j - dj, j)), float(s)))
        i, j = i - di, j - dj
    return out[::-1]


def main() -> None:
    d = Path(resolve("parallel_texts")) / "stedman"
    nl_dir = Path(resolve("gutenberg_nl"))
    en = chapters([d / f for f in EN_FILES], EN_CHAP)
    nl = chapters([nl_dir / f for f in NL_FILES], NL_CHAP, NL_STOP)
    print(f"chapters: English {len(en)}, Dutch {len(nl)}", flush=True)
    assert len(en) == len(nl) == 30, "chapter split failed"
    labse = Labse()
    rows, per_ch, t0 = [], [], time.time()
    for c, (te, tn) in enumerate(zip(en, nl), 1):
        se, sn = sentences(te), sentences(tn)
        beads = align(labse(se), labse(sn))
        paired = [b for b in beads if b[0] and b[1]]
        for ie, jn, s in beads:
            rows.append(dict(chapter=c, bead=f"{len(ie)}-{len(jn)}", score=round(s, 3),
                             en=" ".join(se[i] for i in ie), nl=" ".join(sn[j] for j in jn)))
        per_ch.append(dict(chapter=c, en_sentences=len(se), nl_sentences=len(sn), pairs=len(paired),
                           mean_score=round(float(np.mean([b[2] for b in paired])) if paired else 0.0, 3)))
        print(f"chapter {c:2d}: en {len(se):4d}  nl {len(sn):4d}  pairs {len(paired):4d}  "
              f"mean sim {per_ch[-1]['mean_score']:.3f}  ({time.time() - t0:.0f}s)", flush=True)
    import csv
    with (d / "aligned.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["chapter", "bead", "score", "en", "nl"], delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    pairs = [r for r in rows if "0" not in r["bead"].split("-")]
    stats = dict(chapters=per_ch, pairs=len(pairs), skipped_en=sum(r["bead"] == "1-0" for r in rows),
                 skipped_nl=sum(r["bead"] == "0-1" for r in rows),
                 pairs_score_ge_0_6=sum(r["score"] >= 0.6 for r in pairs),
                 beads={b: sum(r["bead"] == b for r in rows) for b in ("1-1", "1-2", "2-1", "1-0", "0-1")})
    (d / "stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps({k: v for k, v in stats.items() if k != "chapters"}), flush=True)


if __name__ == "__main__":
    main()
