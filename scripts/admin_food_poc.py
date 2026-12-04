"""Admin food POC (Rik, 2 Dec 2026): is there more food talk in some administrative sources than others?

Two sources: all Heinsius letters, and the States General resolutions sampled per decade. Each letter or
resolution is one document. Routing as decided 18 Nov: not recipe books, so the verb route only (a food
word with a cooking/eating verb nearby), noun-centred. Plan: plans/steps/ADMIN_FOOD_POC.md.

    uv run python scripts/admin_food_poc.py harvest    # regex only, no LLM; ~15 min
    uv run python scripts/admin_food_poc.py words      # word-check sheet for Rik
    uv run python scripts/admin_food_poc.py estimate   # rows and LLM time per source/decade
    uv run python scripts/admin_food_poc.py meals      # meal words: Heinsius NL+FR, resolutions, DBNL literature/travel (~30 s)
    uv run python scripts/admin_food_poc.py meals-report
"""

from __future__ import annotations

import argparse
import random
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from data_io import resolve
from data_io.jsonl_io import save_semi_structured
from scripts.build_colonial_kwic import AMBIGUOUS_FUNCTION_WORDS, build_term_pattern, scan_text, verb_first_hits
from trifecta_annotation.adapters.food_snippets import DEFAULT_KWIC_CONTEXT_RADIUS as R
from trifecta_annotation.clear_frame_examples import term_allowed
from trifecta_annotation.text_regime import TextRegime
from trifecta_annotation.vocabulary import alt_label_index, load_food_terms

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "evidence" / "admin_food_poc"
SCRIPT = "scripts/admin_food_poc.py"
CORPUS = "admin_food_poc"
REGIME = TextRegime.ADMIN_TRADE
SEED = 20261202
PER_DECADE = 2000          # resolutions sampled per decade (all, if a decade has fewer)
DECADES = range(1570, 1800, 10)
SECONDS_PER_ROW = 3        # as in triangulation_sample.routed()
INPUTS, COUNTS = "admin_food_poc_kwic_inputs", "admin_food_poc_doc_counts"
YEAR = re.compile(r"\b1[67]\d\d\b")


def _letters(logical: str, source: str) -> list[dict]:
    """One document per line. The files are UTF-7 ('pr+AOk-sent' = 'présent'), so decode before matching."""
    docs = []
    for i, text in enumerate(Path(resolve(logical)).read_bytes().decode("utf-7").splitlines()):
        if text.strip():
            m = YEAR.search(text[:300])
            docs.append(dict(doc_id=f"{source}_{i}", source=source, decade=None,
                             date=m.group(0) if m else None, text=text))
    return docs


def _documents() -> list[dict]:
    docs = _letters("admin_food_poc_heinsius_source", "heinsius")
    df = pd.read_parquet(resolve("admin_food_poc_resolutions_source"), columns=["id", "date", "year", "resolutions_text"])
    df = df[df.resolutions_text.fillna("").str.len() > 0]
    df["decade"] = df.year // 10 * 10
    rng = random.Random(SEED)
    for dec in DECADES:
        part = df[df.decade == dec]
        idx = sorted(rng.sample(range(len(part)), min(PER_DECADE, len(part))))
        for r in part.iloc[idx].itertuples():
            docs.append(dict(doc_id=r.id, source="resolutions", decade=int(dec), date=r.date, text=r.resolutions_text))
    return docs


CHUNK = 20_000  # some 'resolutions' run to 324k chars (mis-segmented); matching slows badly on those


def _chunks(text: str) -> list[tuple[int, str]]:
    """Cut at whitespace into pieces of about CHUNK characters; (start offset, piece)."""
    out, start = [], 0
    while start < len(text):
        end = len(text) if len(text) - start <= CHUNK else (text.rfind(" ", start, start + CHUNK) + 1 or start + CHUNK)
        out.append((start, text[start:end]))
        start = end
    return out


def harvest() -> None:
    if Path(resolve(INPUTS)).exists():
        raise SystemExit(f"{INPUTS} exists; move it aside to rebuild")
    terms = load_food_terms()
    canonical = alt_label_index(terms)
    all_terms = (set(canonical) | {str(p).strip().lower() for p in terms["Pref_label"].dropna()}) - AMBIGUOUS_FUNCTION_WORDS
    pattern = build_term_pattern({t: t for t in all_terms})
    terms_list = sorted(all_terms)

    docs = _documents()
    print(f"{len(docs)} documents ({sum(d['source'] == 'heinsius' for d in docs)} letters)", flush=True)
    rows, counts = [], []
    t0 = time.monotonic()
    for i, d in enumerate(docs, 1):
        common = dict(pattern=pattern, canonical=canonical, source_path=d["doc_id"], title=d["doc_id"],
                      corpus=CORPUS, date=d["date"], regime=REGIME)
        t_doc = time.monotonic()
        nouns, selected = [], []
        for start, chunk in _chunks(d["text"]):
            chunk_nouns = [n for n in scan_text(chunk, **common) if term_allowed(n["target_word"], REGIME)]
            nouns.extend(chunk_nouns)
            if not chunk_nouns:
                continue
            by_word = defaultdict(list)
            for _, v in verb_first_hits(chunk, food_terms_list=terms_list, **common):
                by_word[v["target_word"].lower()].append(v)
            for n in chunk_nouns:
                off = n["target_char_offset"]
                match = next((v for v in by_word.get(n["target_word"].lower(), [])
                              if v["target_char_offset"] - R <= off <= v["target_char_offset"] + R), None)
                if match is None:
                    continue
                n.update(record_id=f"{d['doc_id']}__adm__{start + off}__{n['target_word']}", stratum=d["source"],
                         doc_char_offset=start + off,
                         decade=d["decade"], verb_selected=True, verb_discovery_verb=match["discovery_verb"],
                         verb_frame_hint=match["frame_hint"], tri_set="admin_poc", tri_weight=1.0)
                selected.append(n)
        if (dt := time.monotonic() - t_doc) > 30:
            print(f"  slow document {d['doc_id']}: {len(d['text']):,} chars, {dt:.0f} s", flush=True)
        rows.extend(selected)
        counts.append(dict(doc_id=d["doc_id"], source=d["source"], decade=d["decade"], date=d["date"],
                           chars=len(d["text"]), words=len(d["text"].split()), food=len(nouns), selected=len(selected)))
        if i % 2500 == 0:
            print(f"  {i}/{len(docs)} documents, {len(rows)} verb-selected ({(time.monotonic() - t0) / 60:.1f} min)",
                  flush=True)
    out = save_semi_structured(rows, logical_name=INPUTS,
                               parent_sources=["admin_food_poc_heinsius_source", "admin_food_poc_resolutions_source"],
                               description="Admin food POC: verb-selected food occurrences, noun-centred", script=SCRIPT)
    pd.DataFrame(counts).to_csv(resolve(COUNTS), index=False)
    print(f"wrote {len(rows)} rows -> {out}; {len(counts)} document counts -> {resolve(COUNTS)}", flush=True)


def _load() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = pd.read_json(resolve(INPUTS), lines=True)
    return rows, pd.read_csv(resolve(COUNTS))


def words() -> None:
    """One row per matched word, most frequent first, with three contexts per source. Rik fills `verdict`."""
    rows, _ = _load()
    rows["word"] = rows.target_word.str.lower()
    rng = random.Random(SEED)
    out = []
    for word, g in sorted(rows.groupby("word"), key=lambda kv: -len(kv[1])):
        rec = dict(word=word, heinsius=int((g.stratum == "heinsius").sum()),
                   resolutions=int((g.stratum == "resolutions").sum()), verdict="", note="")
        for src in ("heinsius", "resolutions"):
            ctx = g[g.stratum == src].context_text.tolist()
            for k, c in enumerate(rng.sample(ctx, min(3, len(ctx))), 1):
                rec[f"{src}_{k}"] = re.sub(r"\s+", " ", c)[:400]
        out.append(rec)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "word_check.xlsx"
    with pd.ExcelWriter(path) as xw:
        pd.DataFrame(out).to_excel(xw, index=False, sheet_name="words")
        pd.DataFrame({"verdict": ["food", "not food", "both"],
                      "meaning": ["keep", "drop in these sources (name, money, verb homonym, OCR)",
                                  "keep; the LLM and the precision reading decide per passage"]}
                     ).to_excel(xw, index=False, sheet_name="key")
    print(f"wrote {len(out)} words -> {path}")


def estimate() -> None:
    rows, counts = _load()
    counts["group"] = counts.source.where(counts.source == "heinsius", "res " + counts.decade.astype("Int64").astype(str))
    rows["group"] = rows.stratum.where(rows.stratum == "heinsius", "res " + rows.decade.astype("Int64").astype(str))
    t = counts.groupby("group").agg(documents=("doc_id", "size"), words=("words", "sum"),
                                    food_words=("food", "sum"), verb_selected=("selected", "sum"),
                                    docs_with_selected=("selected", lambda s: int((s > 0).sum())))
    t["per_million_words"] = (t.verb_selected / t.words * 1e6).round(1)
    top = rows.target_word.str.lower().value_counts().head(15)
    n = len(rows)
    lines = ["# Admin food POC: cost estimate (gate G2)", "",
             "Before the word check, so the counts still hold false hits (names, money, homonyms).", "",
             t.reset_index().to_markdown(index=False), "",
             "Most frequent matched words:", "", top.to_frame("n").to_markdown(), "",
             f"Rows to annotate: **{n:,}** (before the word check). LLM time at ~{SECONDS_PER_ROW} s/row: "
             f"**~{n * SECONDS_PER_ROW / 3600:.1f} h** locally.", ""]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "estimate.md").write_text("\n".join(lines))
    print("\n".join(lines))


# Provisional, until Rik's word check (word_check.xlsx) replaces it: matches that are clearly not food in
# these sources, each read in context on 2 Dec 2026.
PROVISIONAL_NOT_FOOD = {
    "geit": "OCR for gelt (money)",
    "hop": "the envoy Hop",
    "hamel": "the envoy Hamel Bruynincx",
    "most": "the verb moest",
    "orange": "the Prince of Orange",
    "munt": "coin", "munte": "coin", "specien": "coins",
    "vlote": "fleet",
    "ham": "a name (Commissaris Ham, F. Ham, polder den Ham)",
    "water": "mostly floods, waterworks, ships put to water",
    "ert": "encoding artefact (+AOs-ert) and word fragments",
    "santen": "a name (Nicolaes van Santen)",
    "vis": "from advis, vis-à-vis",
}


def _when(p) -> str:
    d = pd.Timestamp(p.date) if pd.notna(p.date) and str(p.date) else None
    if d is None:
        return ""
    return f" · {d.year}" if p.stratum == "heinsius" else f" · {d:%Y-%m-%d}"


def _decade(row) -> int | None:
    if row["source"] == "resolutions":
        return int(row["decade"])
    try:
        return int(str(row["date"])[:4]) // 10 * 10
    except ValueError:
        return None


def _poisson_ci(k: int) -> tuple[float, float]:
    from scipy.stats import chi2
    lo = 0.0 if k == 0 else chi2.ppf(0.025, 2 * k) / 2
    return lo, chi2.ppf(0.975, 2 * k + 2) / 2


def _wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    z, p = 1.96, k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    return max(0.0, c - h), min(1.0, c + h)


def _table() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, counts = _load()
    rows["word"] = rows.target_word.str.lower()
    rows["false_hit"] = rows.word.isin(PROVISIONAL_NOT_FOOD)
    clean = rows[~rows.false_hit].assign(doc_id=lambda d: d.record_id.str.split("__adm__").str[0])
    per_doc = clean.groupby("doc_id").size()
    counts["clean"] = counts.doc_id.map(per_doc).fillna(0).astype(int)
    counts["dec"] = counts.apply(_decade, axis=1)
    t = (counts.dropna(subset=["dec"]).groupby(["source", "dec"])
         .agg(documents=("doc_id", "size"), words=("words", "sum"), raw=("selected", "sum"),
              clean=("clean", "sum"), docs_with=("clean", lambda s: int((s > 0).sum()))).reset_index())
    t["dec"] = t.dec.astype(int)
    for c in ("rate", "lo", "hi"):
        t[c] = 0.0
    for i, r in t.iterrows():
        lo, hi = _poisson_ci(int(r.clean))
        t.loc[i, ["rate", "lo", "hi"]] = [r.clean / r.words * 1e6, lo / r.words * 1e6, hi / r.words * 1e6]
        s_lo, s_hi = _wilson(int(r.docs_with), int(r.documents))
        t.loc[i, ["share", "share_lo", "share_hi"]] = [r.docs_with / r.documents, s_lo, s_hi]
    return t, rows


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _kwic(context: str, word: str) -> str:
    s = _esc(re.sub(r"\s+", " ", context))
    return re.sub(rf"(?i)\b({re.escape(_esc(word))})\b", r"<mark>\1</mark>", s)


def _chart(t: pd.DataFrame, ylabel: str = "food passages per million words") -> str:
    """Dot-and-whisker per decade, one series per source, one y-axis (food passages per million words)."""
    W, H, L, Rm, T, B = 960, 380, 64, 120, 20, 44
    t = t[t.words >= 20_000]  # leave out decades with too little text to show a rate
    x0, x1 = 1570, 1790
    ymax = max(t.hi.max(), 1) * 1.1
    X = lambda d: L + (d - x0) / (x1 - x0) * (W - L - Rm)
    Y = lambda v: T + (1 - v / ymax) * (H - T - B)
    g = []
    step = next(s for s in (1, 2, 5, 10, 20, 50, 100) if ymax / s <= 8)
    for v in range(0, int(ymax) + 1, step):
        g.append(f'<line x1="{L}" x2="{W - Rm}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="grid"/>'
                 f'<text x="{L - 8}" y="{Y(v) + 4:.1f}" class="tick" text-anchor="end">{v}</text>')
    for d in range(1580, x1 + 1, 20):
        g.append(f'<text x="{X(d):.1f}" y="{H - B + 20}" class="tick" text-anchor="middle">{d}s</text>')
    g.append(f'<line x1="{L}" x2="{W - Rm}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" class="axis"/>')
    for src, var, label in (("resolutions", "--s1", "Resolutions"), ("heinsius", "--s2", "Heinsius letters")):
        s = t[t.source == src].sort_values("dec")
        if s.empty:
            continue
        off = 5 if src == "heinsius" else 0  # nudge so overlapping decades stay readable
        pts = [(X(r.dec + 5) + off, Y(r.rate)) for r in s.itertuples()]
        g.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" '
                 f'style="stroke:var({var})" stroke-width="2"/>')
        for (x, y), r in zip(pts, s.itertuples()):
            tip = (f"{label}, {r.dec}s: {r.rate:.1f} per million words (95% CI {r.lo:.1f}–{r.hi:.1f}); "
                   f"{r.clean} passages in {r.documents:,} documents, {r.words:,} words")
            g.append(f'<g class="pt" data-tip="{_esc(tip)}">'
                     f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{Y(r.lo):.1f}" y2="{Y(r.hi):.1f}" '
                     f'style="stroke:var({var})" stroke-width="2" stroke-linecap="round"/>'
                     f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" style="fill:var({var})" class="ring"/>'
                     f'<rect x="{x - 10:.1f}" y="{T}" width="20" height="{H - T - B}" fill="transparent"/></g>')
        lx, ly = pts[-1]
        label_y = Y(s.hi.iloc[-1]) - 8 if src == "heinsius" else ly + 4  # Heinsius label above its last whisker
        g.append(f'<text x="{lx + (0 if src == "heinsius" else 12):.1f}" y="{label_y:.1f}" class="dlabel" '
                 f'text-anchor="{"middle" if src == "heinsius" else "start"}">{label}</text>')
    g.append(f'<text x="14" y="{T + (H - T - B) / 2:.0f}" class="tick" text-anchor="middle" '
             f'transform="rotate(-90 14 {T + (H - T - B) / 2:.0f})">{ylabel}</text>')
    return f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Food passages per million words by decade">{"".join(g)}</svg>'


_CSS = """.viz-root{color-scheme:light;--surface-1:#fff;--text-primary:#191919;--text-secondary:#666;--grid:#e7e7e7;--axis:#c2c2c2;
--s1:#257de0;--s2:#f47230;--mark:#fff1b8;--card:#f6f7f9}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;--s1:#338ced;--s2:#e76624;--mark:#5a4a00;--card:#222}}
body{margin:0} .viz-root{background:var(--surface-1);color:var(--text-primary);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;
padding:32px max(24px,calc(50% - 520px))}
h1{font-size:26px;margin:0 0 4px} h2{font-size:19px;margin:36px 0 8px} h3{font-size:16px;margin:20px 0 6px}
h4{margin:12px 0 4px;font-size:15px} .sub,.src,.n,.tick,.note{color:var(--text-secondary)} .n{font-weight:400}
.tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:20px 0}
.tile{background:var(--card);border-radius:10px;padding:14px 16px} .tile b{display:block;font-size:26px}
svg{width:100%;height:auto} .grid{stroke:var(--grid);stroke-width:1} .axis{stroke:var(--axis);stroke-width:1}
.tick{font-size:12px;fill:var(--text-secondary)} .dlabel{font-size:13px;fill:var(--text-primary)}
.ring{stroke:var(--surface-1);stroke-width:2} .pt:hover circle{r:7}
#tip{position:fixed;pointer-events:none;background:var(--text-primary);color:var(--surface-1);padding:6px 9px;border-radius:6px;
font-size:13px;max-width:340px;display:none}
table{border-collapse:collapse;width:100%;font-size:13.5px} th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--grid);vertical-align:top}
.num{text-align:right;font-variant-numeric:tabular-nums} mark{background:var(--mark);color:inherit;padding:0 2px;border-radius:3px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:28px} .ex ul{margin:0;padding-left:18px} .ex li{margin:4px 0;font-size:13.5px}
.src{display:block;font-size:12px} .kwic{font-size:13px} details{margin-top:12px}
.legend span{display:inline-flex;align-items:center;gap:6px;margin-right:18px;font-size:13px}
.legend i{width:10px;height:10px;border-radius:50%;display:inline-block}
"""

_TIP_JS = """<script>
const tip=document.getElementById('tip');
document.querySelectorAll('.pt').forEach(p=>{
 p.addEventListener('mousemove',e=>{tip.textContent=p.dataset.tip;tip.style.display='block';
  tip.style.left=Math.min(e.clientX+14,innerWidth-360)+'px';tip.style.top=(e.clientY+14)+'px';});
 p.addEventListener('mouseleave',()=>tip.style.display='none');});
</script>"""


def report() -> None:
    t, rows = _table()
    rng = random.Random(SEED)

    def examples(src: str, n_words: int = 8, per_word: int = 2) -> str:
        r = rows[(rows.stratum == src) & ~rows.false_hit]
        out = []
        for word, cnt in r.word.value_counts().head(n_words).items():
            ctx = r[r.word == word]
            picks = ctx.iloc[sorted(rng.sample(range(len(ctx)), min(per_word, len(ctx))))]
            items = "".join(f'<li><span class="src">{_esc(str(p.source_path))}'
                            f'{_when(p)}</span>{_kwic(p.context_text, p.target_word)}</li>'
                            for p in picks.itertuples())
            out.append(f'<div class="ex"><h4>{_esc(word)} <span class="n">{cnt}</span></h4><ul>{items}</ul></div>')
        return "".join(out)

    def false_hits() -> str:
        out = []
        for word, why in PROVISIONAL_NOT_FOOD.items():
            r = rows[rows.word == word]
            if r.empty:
                continue
            p = r.iloc[rng.randrange(len(r))]
            out.append(f'<tr><td><b>{_esc(word)}</b></td><td>{_esc(why)}</td>'
                       f'<td class="num">{int((r.stratum == "heinsius").sum())}</td>'
                       f'<td class="num">{int((r.stratum == "resolutions").sum())}</td>'
                       f'<td class="kwic">{_kwic(p.context_text, p.target_word)}</td></tr>')
        return "".join(out)

    def verbs_html() -> str:
        v = rows.verb_discovery_verb.str.lower().value_counts().head(8)
        return ", ".join(f"<i>{_esc(k)}</i> {n}" for k, n in v.items()) + f" (of {len(rows):,} passages)"

    def table_html() -> str:
        head = ("<tr><th>source</th><th>decade</th><th class=num>documents</th><th class=num>words</th>"
                "<th class=num>passages, raw</th><th class=num>passages, cleaned</th>"
                "<th class=num>per million words (95% CI)</th><th class=num>documents with food (95% CI)</th></tr>")
        body = "".join(
            f"<tr><td>{'Heinsius letters' if r.source == 'heinsius' else 'Resolutions'}</td><td>{r.dec}s</td>"
            f"<td class=num>{r.documents:,}</td><td class=num>{r.words:,}</td><td class=num>{r.raw}</td>"
            f"<td class=num>{r.clean}</td><td class=num>{r.rate:.1f} ({r.lo:.1f}–{r.hi:.1f})</td>"
            f"<td class=num>{r.share:.1%} ({r.share_lo:.1%}–{r.share_hi:.1%})</td></tr>"
            for r in t.sort_values(["source", "dec"], ascending=[False, True]).itertuples())
        return f"<table>{head}{body}</table>"

    tot = t.groupby("source")[["documents", "words", "raw", "clean", "docs_with"]].sum()
    h, res = tot.loc["heinsius"], tot.loc["resolutions"]
    same = t[t.dec.isin([1700, 1710])].groupby("source")[["words", "clean"]].sum()
    rate = lambda s: same.loc[s, "clean"] / same.loc[s, "words"] * 1e6
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Food talk in administrative sources: proof of concept</title>
<style>{_CSS}</style>
<body><div class="viz-root">
<h1>Food talk in administrative sources</h1>
<div class="sub">Proof of concept, {pd.Timestamp.today():%d %b %Y}. Heinsius letters (all) against the States General resolutions
({PER_DECADE:,} sampled per decade). <b>Stage: regex harvest only.</b> No LLM yet, and the not-food list is provisional until the word check.</div>

<div class="tiles">
<div class="tile"><b>{rate('heinsius'):.1f}</b>food passages per million words, Heinsius letters, 1700s–1710s</div>
<div class="tile"><b>{rate('resolutions'):.1f}</b>food passages per million words, resolutions, 1700s–1710s</div>
<div class="tile"><b>{(h.raw - h.clean + res.raw - res.clean) / (h.raw + res.raw):.0%}</b>of raw matches were names, money or homonyms (provisional list)</div>
</div>

<h2>Two findings before any LLM run</h2>
<ol>
<li><b>The verb filter barely filters here.</b> In literary texts a verb nearby multiplied the food-frame share 4–10 times (17 Nov).
In these sources the verbs that select passages are mostly generic: {verbs_html()}.
<i>sout</i>/<i>zout</i> also select themselves, because <i>zouten</i> (to salt) is in the verb list.
So these counts are close to plain food-word counts.</li>
<li><b>Food here is mostly a commodity.</b> Salt duties and imports, rye exports, oxen brought in for fattening: trade and provisioning.
Our frames are cooking, eating, cure and preserving, with no trade frame, so the LLM is likely to label much of this as no frame.
Whether trade counts as food talk is a question for Rik before the run.</li>
</ol>

<h2>Food passages per million words, by decade</h2>
<div class="legend"><span><i style="background:var(--s1)"></i>Resolutions (sample)</span><span><i style="background:var(--s2)"></i>Heinsius letters (by year in heading)</span></div>
{_chart(t)}
<p class="note">A passage is a food word with a cooking or eating verb nearby (the verb route, as for all non-recipe texts since 18 Nov).
Whiskers: 95% Poisson interval. Decades with under 20,000 words are left out of the chart but kept in the table.
Hover a point for its numbers.</p>

<h2>Examples of food talk</h2>
<p class="note">The most frequent words left after the provisional cleaning, two random passages each. These are what the LLM will judge next.</p>
<div class="cols"><div><h3>Heinsius letters</h3>{examples('heinsius')}</div><div><h3>Resolutions</h3>{examples('resolutions')}</div></div>

<h2>False hits removed (provisional)</h2>
<p class="note">Read in context; Rik's word check replaces this list. One random passage each.</p>
<table><tr><th>word</th><th>what it is here</th><th class=num>Heinsius</th><th class=num>resolutions</th><th>example</th></tr>{false_hits()}</table>

<h2>Caveats</h2>
<ul>
<li><b>Not yet judged.</b> Counts are regex matches. The LLM run and a hand precision reading per source come next; rates are only comparable after each source's own precision is known.</li>
<li><b>Little time overlap.</b> The letters date c. 1702–1720, so the fair comparison is the 1700s–1710s (the tiles above).</li>
<li><b>Unit length differs.</b> Letters are about twice as long as resolutions, so the share of documents and the rate per word can rank the two differently. Both are in the table.</li>
<li><b>Mis-segmented resolutions.</b> Some rows run to 324k characters (several resolutions in one), which inflates the per-document share in their decade.</li>
<li><b>Transcription noise differs</b> (OCR for the letters, HTR for the resolutions) and can hide food words differently.</li>
</ul>

<details><summary>Table: all decades</summary>{table_html()}</details>
<p class="note">Source: <code>scripts/admin_food_poc.py report</code>; plan in <code>plans/steps/ADMIN_FOOD_POC.md</code>.</p>
</div><div id="tip"></div>
{_TIP_JS}</body></html>"""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.html").write_text(html, encoding="utf-8")
    print(f"wrote {OUT / 'report.html'}")


# Meal words (Rik, 2 Dec 2026: trade does not count; "something more generic like maaltijd, noenmaal, prandium").
# Historical spellings via character classes. `core` counts toward the rate; `trap` is reported apart, because in
# these sources it usually means something else.
MEAL_WORDS = {
    "maaltijd": (r"ma(?:a|e|ae)lt(?:ij|y|i)[dt]{1,2}(?:en|s)?", "core"),
    "noenmaal": (r"noenma(?:a|e|ae)ls?", "core"),
    "middagmaal": (r"middagh?ma(?:a|e|ae)ls?", "core"),
    "ontbijt": (r"ontb(?:ij|y|i)te?n?", "core"),
    "gastmaal": (r"gastma(?:a|e|ae)ls?", "core"),
    "gasterij": (r"gaster(?:ij|y|ie)e?n?", "trap"),
    "banket": (r"ban(?:c?k|qu)ett?e?n?s?", "core"),
    "feestmaal": (r"feestma(?:a|e|ae)ls?", "core"),
    "diner": (r"din(?:eren|eerde|eerden|ee|é|er|ers)", "core"),
    "souper": (r"soup(?:eren|eerde|eerden|ee|é|er|ers)", "core"),
    # 'aen de Tafel van haer Hoogh Mogende' is the assembly's table; 'tafel van de Armen' the poor table
    "aan tafel": (r"a(?:a|e)n (?:de |den )?taf(?:e|f)?l(?!\s+van\s+(?:ha(?:e|a)?re?\b|de[n]?\s+(?:\w+\s+)?arm))", "core"),
    "tafel van H.H.M. / armen": (r"a(?:a|e)n (?:de |den )?taf(?:e|f)?l\s+van\s+(?:ha(?:e|a)?re?\b|de[n]?\s+(?:\w+\s+)?arm)", "trap"),
    "te eten / gegeten": (r"te e{1,2}ten|gege{1,2}ten", "core"),
    # 'Eodem die a prandio', 'post prandium' (HTR also: port/posst prandium): the afternoon session. No meal
    # sense found in the sample, so every prandium is counted apart.
    "prandium": (r"prandi(?:um|o)", "trap"),
    "avondmaal": (r"a(?:v|u)on[dt]ma(?:a|e|ae)ls?", "trap"),
    "collatie": (r"collati(?:e|on)", "trap"),
}
# French letters (Rik, 3 Dec): own lexicon; the Dutch list is not applied to them.
MEAL_WORDS_FR = {
    # 'après-dînée' is the afternoon, not a meal
    "dîner (fr)": (r"(?<!après-)(?<!apres-)d[iî]s?n(?:er|é|ée|és|ez|ons|oit|ait|oient|aient|era|eront|erons|ions|ent|e)", "core"),
    "après-dînée (fr)": (r"apr[eè]s-d[iî]s?n[ée]e?s?", "trap"),
    "souper (fr)": (r"soup(?:er|é|ée|és|ez|ons|oit|ait|oient|aient|era|erons|ions|ent|e)", "core"),
    "déjeuner (fr)": (r"d[eé]s?jeun(?:er|é|és|ez|ons|oit|ait|era|ions|e)", "core"),
    "repas (fr)": (r"repas", "core"),
    "festin (fr)": (r"festins?", "core"),
    "banquet (fr)": (r"banquets?", "core"),
    "à table (fr)": (r"[àa] (?:sa |ma |ta |leur |sa |vostre |votre |nostre |notre )?table", "core"),
    # also 'manger le pais ennemi' (troops foraging), 'manger le pain de L.H.P.' (living off): counted apart
    "manger (fr)": (r"mang(?:er|é|ée|és|ez|eons|eoit|eait|eoient|eaient|era|eront|e|ent)", "trap"),
    "collation (fr)": (r"collations?", "trap"),
}
MEAL_RE = {k: re.compile(rf"(?i)\b(?:{p})\b") for k, (p, _) in MEAL_WORDS.items()}
MEAL_RE_FR = {k: re.compile(rf"(?i)\b(?:{p})\b") for k, (p, _) in MEAL_WORDS_FR.items()}
ALL_MEAL_WORDS = {**MEAL_WORDS, **MEAL_WORDS_FR}
MEAL_DOCS = "admin_food_poc_meal_docs"
SOURCES = {  # key -> (label, how the date is shown)
    "heinsius": "Heinsius letters (Dutch)",
    "heinsius_fr": "Heinsius letters (French)",
    "resolutions": "States General resolutions (sample)",
    "dbnl_literature": "DBNL literature (sample)",
    "dbnl_travel": "DBNL travel accounts",
}

# DBNL sample (Rik, 3 Dec: "a sample for the literature and travel of the dbnl corpus"). Genre from the DBNL genre
# column; travel = a KB GGC travel subject, or a prose/non-fiction title naming a journey (only ~30 works carry a GGC
# travel subject, so the title screen is needed; it is a candidate list, not a genre verdict).
DBNL_YEARS = (1600, 1899)
LIT_GENRES = {"proza", "drama", "poëzie"}
LIT_PER_HALF_CENTURY = 25
TRAVEL_TITLE = re.compile(r"\b(?:reis|reys|reize|reyze|reistogt|togt|tocht|voyagie)", re.I)


def _dbnl_documents() -> list[dict]:
    import zipfile
    from scripts.indies_names_dbnl import plain
    from trifecta_annotation.corpus_genre_join import load_genre_records
    from trifecta_annotation.dbnl_genre import work_stem, xml_filenames_by_stem

    zip_path = resolve("dbnl_xml")
    files = xml_filenames_by_stem(zip_path)
    travel, lit, seen = [], defaultdict(list), set()
    for r in load_genre_records():
        y = r.get("year")
        if r.get("id_scheme") != "dbnl_ti_id" or not y or not (DBNL_YEARS[0] <= y <= DBNL_YEARS[1]):
            continue
        stem = work_stem(r["ti_id"])
        if stem not in files or stem in seen:
            continue
        seen.add(stem)
        a = r.get("genre_assertions") or []
        genre = {x["value"] for x in a if x["scheme"] == "dbnl_genre"}
        subj = [str(x["value"]).lower() for x in a if x["scheme"] == "ggc_subject"]
        is_travel = not genre & {"poëzie", "drama"} and (
            any("reis" in v and "tijdreis" not in v for v in subj)
            or (genre & {"proza", "non-fictie"} and TRAVEL_TITLE.search(r.get("titel") or "")))
        w = (stem, files[stem], r.get("titel") or stem, y)
        if is_travel:
            travel.append(w)
        elif genre & LIT_GENRES:
            lit[y // 50 * 50].append(w)
    rng = random.Random(SEED)
    chosen = [("dbnl_travel", w) for w in sorted(travel)]
    for half in sorted(lit):
        ws = sorted(lit[half])
        chosen += [("dbnl_literature", w) for w in rng.sample(ws, min(LIT_PER_HALF_CENTURY, len(ws)))]
    docs = []
    with zipfile.ZipFile(zip_path) as z:
        for src, (stem, fn, title, y) in chosen:
            docs.append(dict(doc_id=stem, source=src, decade=None, date=str(y), title=title,
                             text=plain(z.read(fn).decode("utf-8", errors="replace"))))
    print(f"DBNL: {len(travel)} travel works, {len(chosen) - len(travel)} literature works sampled", flush=True)
    return docs
MEAL_HITS = "admin_food_poc_meal_hits"
# Read in context (2 Dec): in the resolutions "aan tafel" is the assembly's table or the Holy Ghost (poor) table,
# never a meal in the sample; in the letters it is dining.
TRAP_IN_SOURCE = {("aan tafel", "resolutions")}


def meals() -> None:
    """Count meal words: letters (Dutch and French), the sampled resolutions (same sample and seed as `harvest`),
    and the DBNL literature/travel sample. Regex only; French letters get the French list."""
    docs = _documents() + _letters("admin_food_poc_heinsius_fr_source", "heinsius_fr") + _dbnl_documents()
    hits, rows = [], []
    for d in docs:
        lex, words = (MEAL_RE_FR, MEAL_WORDS_FR) if d["source"] == "heinsius_fr" else (MEAL_RE, MEAL_WORDS)
        rows.append(dict(doc_id=d["doc_id"], source=d["source"], decade=d["decade"], date=d["date"],
                         title=d.get("title", ""), words=len(d["text"].split())))
        for word, rx in lex.items():
            for m in rx.finditer(d["text"]):
                a, b = m.span()
                hits.append(dict(doc_id=d["doc_id"], source=d["source"], date=d["date"], word=word,
                                 kind=("trap" if (word, d["source"]) in TRAP_IN_SOURCE else words[word][1]),
                                 match=m.group(0), offset=a,
                                 context=d["text"][max(0, a - 220):b + 220]))
    pd.DataFrame(rows).to_csv(resolve(MEAL_DOCS), index=False)
    pd.DataFrame(hits).to_csv(resolve(MEAL_HITS), index=False)
    h = pd.DataFrame(hits)
    print(f"wrote {len(rows)} documents -> {resolve(MEAL_DOCS)}; {len(h)} hits -> {resolve(MEAL_HITS)}")
    print(h.groupby(["word", "source"]).size().unstack(fill_value=0).to_string())


def _meal_table() -> tuple[pd.DataFrame, pd.DataFrame]:
    hits = pd.read_csv(resolve(MEAL_HITS))
    counts = pd.read_csv(resolve(MEAL_DOCS))
    core = hits[hits.kind == "core"]
    counts["clean"] = counts.doc_id.map(core.groupby("doc_id").size()).fillna(0).astype(int)
    counts["dec"] = counts.apply(_decade, axis=1)
    t = (counts.dropna(subset=["dec"]).groupby(["source", "dec"])
         .agg(documents=("doc_id", "size"), words=("words", "sum"), clean=("clean", "sum"),
              docs_with=("clean", lambda s: int((s > 0).sum()))).reset_index())
    t["dec"] = t.dec.astype(int)
    for i, r in t.iterrows():
        lo, hi = _poisson_ci(int(r.clean))
        t.loc[i, ["rate", "lo", "hi"]] = [r.clean / r.words * 1e6, lo / r.words * 1e6, hi / r.words * 1e6]
        s_lo, s_hi = _wilson(int(r.docs_with), int(r.documents))
        t.loc[i, ["share", "share_lo", "share_hi"]] = [r.docs_with / r.documents, s_lo, s_hi]
    return t, hits


WINDOW = (1650, 1799)  # DBNL sample around the letters (c. 1702-1720); resolutions and DBNL limited to it
ORDER = ["resolutions", "heinsius", "heinsius_fr", "dbnl_literature", "dbnl_travel"]


def _by_source(t_docs: pd.DataFrame, n_boot: int = 2000) -> pd.DataFrame:
    """Rate per million words per source in WINDOW, with a 95% bootstrap interval over documents (mentions cluster
    within a work, so a Poisson interval over words would be far too narrow for the DBNL books)."""
    import numpy as np
    rng = np.random.default_rng(SEED)
    out = []
    for src in ORDER:
        d = t_docs[(t_docs.source == src) & t_docs.dec.between(*WINDOW)]
        k, w = d.clean.to_numpy(float), d.words.to_numpy(float)
        idx = rng.integers(0, len(d), size=(n_boot, len(d)))
        boot = k[idx].sum(1) / w[idx].sum(1) * 1e6
        out.append(dict(source=src, documents=len(d), words=int(w.sum()), clean=int(k.sum()),
                        docs_with=int((k > 0).sum()), rate=k.sum() / w.sum() * 1e6,
                        lo=float(np.percentile(boot, 2.5)), hi=float(np.percentile(boot, 97.5))))
    return pd.DataFrame(out)


def _row_chart(s: pd.DataFrame) -> str:
    """One row per source: dot = rate, whisker = bootstrap 95% interval. One hue; rows carry the identity."""
    W, row, L, Rm, T = 960, 46, 250, 70, 16
    H = T + row * len(s) + 40
    xmax = s.hi.max() * 1.08
    step = next(v for v in (5, 10, 20, 25, 50, 100) if xmax / v <= 8)
    X = lambda v: L + v / xmax * (W - L - Rm)
    g = []
    for v in range(0, int(xmax) + 1, step):
        g.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{T}" y2="{H - 34}" class="grid"/>'
                 f'<text x="{X(v):.1f}" y="{H - 16}" class="tick" text-anchor="middle">{v}</text>')
    for i, r in enumerate(s.itertuples()):
        y = T + row * i + row / 2
        tip = (f"{SOURCES[r.source]}: {r.rate:.1f} per million words (95% bootstrap {r.lo:.1f}–{r.hi:.1f}); "
               f"{r.clean} mentions in {r.documents:,} documents, {r.words:,} words")
        g.append(f'<text x="{L - 12}" y="{y + 4:.1f}" class="dlabel" text-anchor="end">{_esc(SOURCES[r.source])}</text>'
                 f'<g class="pt" data-tip="{_esc(tip)}"><rect x="{L}" y="{y - row / 2:.1f}" width="{W - L - Rm}" height="{row}" fill="transparent"/>'
                 f'<line x1="{X(r.lo):.1f}" x2="{X(r.hi):.1f}" y1="{y:.1f}" y2="{y:.1f}" style="stroke:var(--s1)" stroke-width="2" stroke-linecap="round"/>'
                 f'<circle cx="{X(r.rate):.1f}" cy="{y:.1f}" r="6" style="fill:var(--s1)" class="ring"/>'
                 f'<text x="{X(r.hi) + 8:.1f}" y="{y + 4:.1f}" class="tick">{r.rate:.0f}</text></g>')
    g.append(f'<line x1="{L}" x2="{L}" y1="{T}" y2="{H - 34}" class="axis"/>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Meal mentions per million words by source">{"".join(g)}'
            f'<text x="{L + (W - L - Rm) / 2:.0f}" y="{H - 1}" class="tick" text-anchor="middle">meal mentions per million words</text></svg>')


def meals_report() -> None:
    t, hits = _meal_table()
    docs = pd.read_csv(resolve(MEAL_DOCS))
    core_per_doc = hits[hits.kind == "core"].groupby("doc_id").size()
    docs["clean"] = docs.doc_id.map(core_per_doc).fillna(0).astype(int)
    docs["dec"] = docs.apply(_decade, axis=1)
    s = _by_source(docs)
    rng = random.Random(SEED)
    hits["date"] = hits["date"].astype(str).where(hits["date"].notna(), "")
    titles = docs.set_index("doc_id").title.fillna("").to_dict()

    def when(r) -> str:
        if not r.date:
            return ""
        return f" · {r.date[:10]}" if r.source == "resolutions" else f" · {r.date[:4]}"

    def label(r) -> str:
        t_ = titles.get(r.doc_id, "")
        return _esc(f"{t_[:70]} ({r.doc_id})" if isinstance(t_, str) and t_ else r.doc_id)

    def kwic(r) -> str:
        c = re.sub(r"\s+", " ", str(r.context))
        i = c.find(str(r.match))
        c = c[max(0, i - 200):i + len(str(r.match)) + 160] if i >= 0 else c
        return re.sub(re.escape(_esc(str(r.match))), lambda m: f"<mark>{m.group(0)}</mark>", _esc(c), count=1)

    def examples(src: str, per_word: int = 2, n_words: int = 6) -> str:
        h = hits[(hits.source == src) & (hits.kind == "core")]
        out = []
        for word, cnt in h.word.value_counts().head(n_words).items():
            g = h[h.word == word]
            picks = g.iloc[sorted(rng.sample(range(len(g)), min(per_word, len(g))))]
            items = "".join(f'<li><span class="src">{label(r)}{when(r)}</span>{kwic(r)}</li>' for r in picks.itertuples())
            out.append(f'<div class="ex"><h4>{_esc(word)} <span class="n">{cnt}</span></h4><ul>{items}</ul></div>')
        return "".join(out) or '<p class="note">None in the sample.</p>'

    why = {"prandium": "resolutions: the afternoon session ('Eodem die a prandio')",
           "avondmaal": "the Lord's Supper or the Last Supper about as often as supper (DBNL)",
           "collatie": "collation of documents, or of a benefice", "collation (fr)": "light meal or collation of documents",
           "tafel van H.H.M. / armen": "the assembly's table, or the poor table",
           "aan tafel": "resolutions only: the assembly's table or the Holy Ghost table (elsewhere dining, and counted)",
           "gasterij": "innkeeping (gasterie houders)", "après-dînée (fr)": "the afternoon",
           "manger (fr)": "also troops 'eating the country', living off someone's bread"}

    def traps() -> str:
        out = []
        for word in ALL_MEAL_WORDS:
            g = hits[(hits.word == word) & (hits.kind == "trap")]
            if g.empty:
                continue
            r = g.iloc[rng.randrange(len(g))]
            cells = "".join(f'<td class="num">{int((g.source == src).sum())}</td>' for src in ORDER)
            out.append(f'<tr><td><b>{_esc(word)}</b></td><td>{why.get(word, "")}</td>{cells}<td class="kwic">{kwic(r)}</td></tr>')
        return "".join(out)

    short = {"resolutions": "Res.", "heinsius": "Heins. NL", "heinsius_fr": "Heins. FR", "dbnl_literature": "DBNL lit.",
             "dbnl_travel": "DBNL travel"}
    heads = "".join(f"<th class=num>{short[x]}</th>" for x in ORDER)
    per_word = (hits.groupby(["word", "kind", "source"]).size().unstack(fill_value=0)
                .reindex(columns=ORDER, fill_value=0).reset_index())
    pw_rows = "".join(f"<tr><td>{_esc(r.word)}</td><td>{r.kind}</td>"
                      + "".join(f"<td class=num>{getattr(r, x)}</td>" for x in ORDER) + "</tr>"
                      for r in per_word.itertuples())
    pw_html = f"<table><tr><th>word</th><th>counted</th>{heads}</tr>{pw_rows}</table>"
    t["half"] = t.dec // 50 * 50
    hc = t.groupby(["source", "half"])[["documents", "words", "clean", "docs_with"]].sum().reset_index()
    hc_rows = "".join(f"<tr><td>{SOURCES[r.source]}</td><td>{r.half}–{r.half + 49}</td><td class=num>{r.documents:,}</td>"
                      f"<td class=num>{r.words:,}</td><td class=num>{r.clean}</td><td class=num>{r.clean / r.words * 1e6:.1f}</td></tr>"
                      for r in hc.sort_values(["source", "half"], key=lambda c: c.map(ORDER.index) if c.name == "source" else c).itertuples())
    hc_html = ("<table><tr><th>source</th><th>years</th><th class=num>documents</th><th class=num>words</th>"
               f"<th class=num>meal mentions</th><th class=num>per million words</th></tr>{hc_rows}</table>")
    trav = docs[docs.source == "dbnl_travel"].sort_values("date")
    trav_html = "<table><tr><th>year</th><th>title</th><th class=num>words</th><th class=num>meal mentions</th></tr>" + "".join(
        f"<tr><td>{r.date}</td><td>{_esc(str(r.title))}</td><td class=num>{r.words:,}</td><td class=num>{r.clean}</td></tr>"
        for r in trav.itertuples()) + "</table>"
    sx = s.set_index("source")
    tile = lambda src, extra="": (f'<div class="tile"><b>{sx.loc[src, "rate"]:.0f}</b>{SOURCES[src]}{extra}</div>')
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Meals in administrative and other sources: proof of concept</title><style>{_CSS}
.tiles{{grid-template-columns:repeat(5,1fr)}} .tile b{{font-size:24px}}</style>
<body><div class="viz-root">
<h1>Meals in administrative and other sources</h1>
<div class="sub">Proof of concept, {pd.Timestamp.today():%d %b %Y}. Food talk taken as <b>meals and eating occasions</b>
(maaltijd, middagmaal, aan tafel, te eten; French dîner, souper, repas…), not trade (Rik, 2 Dec). Five sources: Heinsius letters
in Dutch and in French (all), States General resolutions ({PER_DECADE:,} per decade), and from DBNL a sample of literature
(prose, drama, poetry; {LIT_PER_HALF_CENTURY} works per half-century) and all travel accounts found. Regex only; words that usually
mean something else in a source are counted apart.</div>

<div class="tiles">{tile("resolutions")}{tile("heinsius")}{tile("heinsius_fr")}{tile("dbnl_literature")}{tile("dbnl_travel")}</div>
<p class="note">Meal mentions per million words, {WINDOW[0]}–{WINDOW[1]} (letters: all, c. 1702–1720).</p>

<h2>Where the meals are</h2>
<ul>
<li><b>A ladder from deciding to narrating.</b> Resolutions record meals almost never (about 5 per million words), the
letters ten times as often (about 50), literature twice that again (about 120), and travel accounts most (about 200).
How much a genre says about meals tracks how much it narrates daily life.</li>
<li><b>The language of the letters barely matters.</b> Heinsius's French correspondents mention meals at about the same
rate as the Dutch ones (57 against 47, intervals overlapping), and in the same way: who dined with the king, an
invitation that did or did not come.</li>
<li><b>In literature and travel, meals are scenes and provisions</b>: a fine dinner at the hotel, the rice pot on the fire
before supper, what a village holy man may take to eat. In the letters they are occasions for politics; in the resolutions, costs and protocol.</li>
</ul>

<h2>Meal mentions per million words, {WINDOW[0]}–{WINDOW[1]}</h2>
{_row_chart(s)}
<p class="note">Whiskers: 95% bootstrap interval over documents (letters, resolutions, books). The DBNL rows rest on
{int(sx.loc["dbnl_literature", "documents"])} and {int(sx.loc["dbnl_travel", "documents"])} works in this window, and mentions cluster within a work, hence the wider intervals.
Hover a row for its numbers. The same figures by half-century, over 1600–1899, are in the tables below.</p>

<h2>Examples</h2>
<p class="note">Up to six most frequent meal words per source, two random passages each.</p>
{"".join(f'<details{" open" if i < 2 else ""}><summary><b>{SOURCES[src]}</b></summary>{examples(src)}</details>' for i, src in enumerate(["heinsius_fr", "dbnl_travel", "dbnl_literature", "heinsius", "resolutions"]))}

<h2>Traps, counted apart</h2>
<table><tr><th>word</th><th>what it often is</th>{heads}<th>example</th></tr>{traps()}</table>

<h2>Resolutions and Dutch letters by decade</h2>
<div class="legend"><span><i style="background:var(--s1)"></i>Resolutions (sample)</span><span><i style="background:var(--s2)"></i>Heinsius letters, Dutch</span></div>
{_chart(t[t.source.isin(["resolutions", "heinsius"])], "meal mentions per million words")}
<p class="note">Whiskers: 95% Poisson interval. Decades with under 20,000 words left out.</p>

<h2>Caveats</h2>
<ul>
<li><b>Unit differs.</b> A letter or a resolution is a short document; a DBNL work is a whole book. Only the per-word rate is comparable across them, not the share of documents.</li>
<li><b>Travel is a title screen, not a genre verdict.</b> Only about 30 DBNL works carry a KB travel subject, so prose or non-fiction titles naming a journey (reis, reyse, togt, voyagie) are added; poetry and drama are left out. That includes fictional journeys (Robinson Crusoe, Prikkebeen, Jules Verne). The list is below.</li>
<li><b>Few books.</b> In {WINDOW[0]}–{WINDOW[1]} the travel row rests on {int(sx.loc["dbnl_travel", "documents"])} works; one (Witsen's Noord en Oost Tartarye, 1705, 750k words) weighs heavily.</li>
<li><b>Precision read by me in samples, not by Rik.</b> Mixed words (avondmaal, French manger) are counted apart, which lowers the DBNL and French rates somewhat.</li>
<li><b>Genre, not appetite.</b> The ladder measures what each genre records, not how much people ate.</li>
</ul>

<details><summary>Table: words per source</summary>{pw_html}</details>
<details><summary>Table: by half-century, 1600–1899</summary>{hc_html}</details>
<details><summary>Table: the DBNL travel works</summary>{trav_html}</details>
<p class="note">Source: <code>scripts/admin_food_poc.py meals</code> and <code>meals-report</code>; plan in <code>plans/steps/ADMIN_FOOD_POC.md</code>.
The first report (food words with a verb nearby): <a href="report.html">report.html</a>.</p>
</div><div id="tip"></div>{_TIP_JS}</body></html>"""
    (OUT / "meals.html").write_text(html, encoding="utf-8")
    print(f"wrote {OUT / 'meals.html'}")
    print(s.round(1).to_string())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["harvest", "words", "estimate", "report", "meals", "meals-report"])
    a = ap.parse_args()
    {"harvest": harvest, "words": words, "estimate": estimate, "report": report, "meals": meals, "meals-report": meals_report}[a.command]()


if __name__ == "__main__":
    main()
