"""Fetch Dutch Project Gutenberg texts missing from the corpus (plans/steps/TWO_SIDED_VOCAB.md, step 2).

Selection (from the Gutenberg catalogue, checked 5 Dec 2026):
- cookbooks: Davidis 1873 (#37790), Valk-Heijnsdijk c.1921 (#25139); and the proofread versions of Visser 1911
  (#57495, same edition as our re-OCR: gold for recipe boundaries) and Oost-Indisch kookboek (#64339, a
  different edition from our 1913 copy);
- the whole series *De Aarde en haar Volken* (157 issues, 1868–1917), region from LoCC (DS = Asia);
- other colonial travel and medicine titles listed in SELECTED.

For each: the .txt and the HTML (headings = structure). Polite: one request every 2 s, skips files already present.
Output: scratch `gutenberg_nl` (data_manifest.toml), with selection.csv.
Run: env -u VIRTUAL_ENV uv run python scripts/fetch_gutenberg_nl.py
"""
from __future__ import annotations

import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

CATALOG_URL = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv"
UA = {"User-Agent": "trifecta-annotation research fetch (polite, 1 req/2s)"}
COOKBOOK = {37790, 25139, 57495, 64339}
SELECTED = {
    # colonial travel outside the series
    8096: "travel", 8097: "travel", 8098: "travel", 8099: "travel", 28259: "travel", 29507: "travel",
    38980: "travel", 39146: "travel", 48449: "travel", 50675: "travel", 53857: "travel", 57959: "travel",
    62550: "travel", 69120: "travel", 73800: "travel", 79256: "travel", 79881: "travel",
    # medicine
    15690: "medicine", 18976: "medicine", 19072: "medicine", 22868: "medicine", 75911: "medicine",
}
REGION = {"DS": "Asia", "DT": "Africa", "DU": "Oceania", "F": "Americas", "E": "Americas", "G": "polar/general"}


def _get(url: str) -> bytes | None:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
            return r.read()
    except Exception as e:  # noqa: BLE001
        print(f"  failed {url}: {e}", flush=True)
        return None


def main() -> None:
    out = Path(resolve("gutenberg_nl"))
    out.mkdir(parents=True, exist_ok=True)
    cat_path = out / "pg_catalog.csv"
    if not cat_path.exists():
        cat_path.write_bytes(_get(CATALOG_URL) or b"")
    cat = pd.read_csv(cat_path)
    nl = cat[cat.Language.fillna("").str.split("; ").apply(lambda x: "nl" in x)].copy()
    series = nl.Title.str.contains("Aarde en haar", case=False, na=False)
    nl["kind"] = None
    nl.loc[series, "kind"] = "travel (De Aarde en haar Volken)"
    nl.loc[nl["Text#"].isin(COOKBOOK), "kind"] = "cookbook"
    for n, k in SELECTED.items():
        nl.loc[nl["Text#"] == n, "kind"] = k
    sel = nl[nl.kind.notna()].copy()
    loc = sel.LoCC.fillna("")
    sel["region"] = [next((v for k, v in REGION.items() if l.startswith(k)), "Europe/other" if l.startswith("D") else "")
                     for l in loc]
    sel["title_clean"] = sel.Title.str.replace(r"\s+", " ", regex=True)
    sel[["Text#", "kind", "region", "title_clean", "Authors", "LoCC", "Subjects"]].to_csv(out / "selection.csv", index=False)
    print(f"selected {len(sel)}: {sel.kind.value_counts().to_dict()}", flush=True)

    t0, done = time.time(), 0
    for i, n in enumerate(sel["Text#"], 1):
        for suffix, url in (("txt", f"https://www.gutenberg.org/cache/epub/{n}/pg{n}.txt"),
                            ("html", f"https://www.gutenberg.org/cache/epub/{n}/pg{n}-images.html")):
            p = out / f"pg{n}.{suffix}"
            if p.exists() and p.stat().st_size > 0:
                continue
            data = _get(url)
            if data:
                p.write_bytes(data)
                done += 1
            time.sleep(2)
        if i % 10 == 0 or i == len(sel):
            print(f"{i}/{len(sel)} texts, {done} files fetched, {time.time() - t0:.0f}s", flush=True)
    print(f"done: {out}", flush=True)


if __name__ == "__main__":
    main()
