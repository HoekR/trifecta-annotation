"""Dutch PRESERVING silver for the one tagger, from the Preservare recipe dataset (plans/steps/ONE_TAGGER.md; Rik, 7 Dec:
"kun je meer nederlandse conserveervoorbeelden uit preservare halen?").

Preservare labels practices per recipe, not per word, so spans have to be made:
1. all recipes; the title is the judge (a preserving verb in the title: 57/59 preserving by the human practice tags;
   preservare's automatic technique labels are too noisy to pre-filter: salting = salt as an ingredient);
2. recipe TITLES only (Rik, 7 Dec): the title governs, the body instantiates ("Abricosen hoe men die Confyten zal",
   then "kookt ze in suiker"); a sentence tagger cannot see the title, so body steps are left out rather than
   given an inherited label (that would teach it preserving in plain cooking steps). Titles holding a preserving verb form (ANCHORS: inflected historical spellings, not nouns
   like `zout`, `pekel`, `suiker`, which are the medium, not the act);
3. rules only, no tagger (a tagger trained on Dutch gold would leak it into CV): anchors -> PR_LU, and the title's
   fixed patterns (`X , hoe men die V zal`, `GEDROOGDE X`, `V van X en Y`) give what is preserved as
   PR_Food_Patient (title_roles); titles without a known pattern are dropped;
   all other layers are written `-` (never annotated: no loss), so only the preserving layer is learned from this;
4. sentences that resemble a Dutch gold sentence (token Jaccard >= 0.5) are dropped: no test leakage.

Run: env -u VIRTUAL_ENV uv run python scripts/preservare_silver.py
Output: scratch `one_tagger/data_silver/preservare.{bio.tsv,jsonl}`, `preservare_sample.md` (for reading).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from taaleigen import toks  # noqa: E402
from trifecta_annotation.frame_verb_recipes import DEFAULT_RECIPE_DATASET_PATH  # noqa: E402

COLUMNS = ["FOOD_ENTITY", "FOOD_ATTRIBUTES", "DESCRIPTOR", "COOKING_CREATION", "PRESERVING", "CURE", "INGREDIENTS",
           "INGESTION"]
PR = 4
# preserving acts, historical spellings; verb forms only (ge-/in- participles, infinitives, finite -t/-d forms)
ANCHORS = re.compile(r"""^(
    (ge)?[ck]on?f[iy]+j?t(en|e|s)? | ge[ck]onf[iy]+j?t |                       # konfijten, confyten, gekonfijt
    in(ge)?le[gc]{1,2}h?(en|t|d|de|ht)? | inleyt | ingeleyt |                       # inleggen, ingeleght
    in(ge)?ma[ae]?[ck]+(en|t|te)? |                                            # inmaken, ingemaeckt
    (in)?ge[zs]out(en|e)? | [zs]out(t|en) | in[zs]out(en)? |                   # gezouten, ingezouten, zouten
    (in|ge)?pekel(en|t|d|de) |                                                  # pekelen, gepekeld
    (ge)?droo?gh?(en|t|d|de) | droo?ght |                                       # droogen, gedroogd
    (ge)?roo?[ck]+(en|t|te) | gerook(t|te) |                                    # rooken, gerookt (also tobacco)
    (in)?(ge)?[zs]ult(en|e)? |                                                  # zulten
    be(waa?ren|waert|waart|waard|waerd|waerden|waarde) |                         # bewaren
    (ge)?su[iy]?[ck]+er(en|t|d|de) |                                            # suikeren, gesuykert
    (ge)?gist(en|e)? | ge?ferment\w* | verzuur?(en|t|d) |                       # gisten, fermenteren
    conserv\w+ | (ge)?weck\w* | inbli[ck]\w*                                     # modern
)$""", re.X | re.I)
NOT = {"zult", "sult", "gist", "geest", "droog", "droge", "drooge", "rook", "rooke", "zout", "sout", "pekel", "suiker", "suyker"}  # nouns/adj; zult = 'gij zult' (you shall), gist = yeast
HUMAN = re.compile(r"konfijt|confijt|inleggen|inmaken|zult|bewaren|drogen|droogen|zouten|pekel|roken|rooken|"
                   r"suikeren|gisten|conserv", re.I)
SPLIT = re.compile(r"(?<=[.;:?!])\s+")


STOP = {"om", "dat", "die", "in", "zonder", "voor", "aan", "hoe", "hoemen", "men", "zal", "sal", "te", "is", "gestoofd"}
SEP = {",", "en", "ende", "oft", "of", "."}
FUNC = {"hoe", "dat", "men", "hoemen", "van", "de", "het", "den", "der", "des", "een"}


def title_roles(ts: list[str], anchors: list[int]) -> list[str]:
    """PRESERVING tags for a recipe title from its fixed patterns: `X , hoe men die V zal`, `Hoemen X V sal`,
    `V van X , Y en Z`, `GEDROOGDE X`. Anchors -> PR_LU; the food noun phrases -> PR_Food_Patient (one span per
    coordinated item). Returns [] when no pattern applies."""
    low = [t.lower() for t in ts]
    a = anchors[0]
    if "hoe" in low and low.index("hoe") > 1:  # "X , hoe men die V zal" (comma optional)
        lo, hi = 0, low.index("hoe") - (low[low.index("hoe") - 1] == ",")
        if lo <= a < hi and "van" in low[:a]:  # "Taart van geconfyte Citroenen , hoe ...": food after the anchor
            lo = a + 1
    elif low[0] in ("hoemen", "hoe"):
        lo = 1 + (low[1:3] == ["dat", "men"]) * 2
        hi = a
    elif a == 0 or (a == 1 and low[0] == "."):
        lo, hi = a + 1, len(ts)
        if lo < hi and low[lo] == "van":
            lo += 1
    else:
        return []
    tags = ["O"] * len(ts)
    for i in anchors:
        tags[i] = "B-PR_LU"
    span = False
    for i in range(lo, hi):
        w = low[i]
        if w in STOP:
            break
        if w == "-" and span and i + 1 < hi and ts[i + 1][0].isalpha():  # Citroen - Snippers: one food
            tags[i] = "I-PR_Food_Patient"
            continue
        if i in anchors or w in SEP or w in FUNC or not ts[i][0].isalpha():
            span = False
            continue
        tags[i] = ("I-" if span else "B-") + "PR_Food_Patient"
        span = True
    return tags if any(t.endswith("Patient") for t in tags) else []


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def gold_nl(data: Path) -> list[set]:
    meta = [json.loads(x) for x in (data / "sentences.jsonl").read_text().splitlines()]
    sents, cur = [], []
    for line in (data / "joint.bio.tsv").read_text(encoding="utf-8").split("\n")[1:]:
        if line.strip():
            cur.append(line.split("\t")[0].lower())
        elif cur:
            sents.append(cur)
            cur = []
    if cur:
        sents.append(cur)
    return [set(s) for s, m in zip(sents, meta) if m["source"] == "nl_gold"]


def main() -> None:
    import pandas as pd

    ap = argparse.ArgumentParser()
    ap.add_argument("--max-tokens", type=int, default=80)
    args = ap.parse_args()
    root = Path(resolve("one_tagger"))
    out = root / "data_silver"
    out.mkdir(exist_ok=True)

    rec = pd.read_csv(DEFAULT_RECIPE_DATASET_PATH)
    sel = rec  # the title itself is the judge: a preserving verb in the title is ~100% precise against the human
    # practice tags (57/59, the 2 others borderline); preservare's automatic technique labels are not (salting = salt
    # as an ingredient), so they no longer pre-filter
    print(f"recipes: {len(rec)}", flush=True)

    gold = gold_nl(root / "data")
    cands, why = [], Counter()
    for _, r in sel.iterrows():
        if not isinstance(r["Title"], str):
            continue
        ts = toks(re.sub(r"^\s*\d+\s*", "", r["Title"]))[: args.max_tokens]
        hits = [i for i, t in enumerate(ts) if ANCHORS.match(t) and t.lower() not in NOT]
        if not hits:
            why["title without a preserving verb"] += 1
            continue
        if any(jaccard({t.lower() for t in ts}, g) >= 0.5 for g in gold):
            why["leak (like a Dutch gold sentence)"] += 1
            continue
        cands.append(dict(recipe=int(r["id"]), date=str(r.get("Lookup Date", "")), tokens=ts, anchors=hits))
    print(f"titles with a preserving verb: {len(cands)}; dropped {dict(why)}", flush=True)

    forced, patients, by_rule, kept_roles, verbs = 0, 0, 0, Counter(), Counter()
    rows, meta, kept = [], [], []
    for c in cands:
        verbs.update(c["tokens"][i].lower() for i in c["anchors"])
        pr = title_roles(c["tokens"], c["anchors"])
        if not pr:  # no fixed title pattern: dropped (no tagger fallback, which would leak Dutch gold into CV)
            why["title without a known pattern"] += 1
            continue
        by_rule += 1
        patients += sum(x == "B-PR_Food_Patient" for x in pr)
        for i in range(1, len(pr)):  # repair I- without a matching preceding tag
            if pr[i].startswith("I-") and pr[i - 1][2:] != pr[i][2:]:
                pr[i] = "B-" + pr[i][2:]
        kept_roles.update(x[2:] for x in pr if x.startswith("B-"))
        c["pr"] = pr
        kept.append(c)
        for t, x in zip(c["tokens"], pr):
            rows.append("\t".join([t] + ["-"] * PR + [x] + ["-"] * (len(COLUMNS) - PR - 1)))
        rows.append("")
        meta.append(dict(source="nl_preservare", lang="nl", tier="silver", doc=f"preservare:{c['recipe']}",
                         date=c["date"]))
    (out / "preservare.bio.tsv").write_text("token\t" + "\t".join(COLUMNS) + "\n\n" + "\n".join(rows), encoding="utf-8")
    (out / "preservare.jsonl").write_text("".join(json.dumps(m) + "\n" for m in meta))
    print(f"titles read by pattern: {by_rule} of {len(cands)} (dropped {dict(why)}); food spans: {patients}")
    print(f"PRESERVING spans: {dict(kept_roles)}")
    print(f"most frequent anchors: {verbs.most_common(25)}")

    L = ["# Preservare silver: sample (PRESERVING layer)", ""]
    for c in kept[:: max(1, len(kept) // 50)]:
        L.append(f"- recipe {c['recipe']} ({c['date']}): " + " ".join(
            f"[{t}]{{{x[2:]}}}" if x != "O" else t for t, x in zip(c["tokens"], c["pr"])))
    (out / "preservare_sample.md").write_text("\n".join(L) + "\n")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
