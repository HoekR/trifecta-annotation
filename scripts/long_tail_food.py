"""Long tail, step 1 (Rik, 3 Dec 2026): a long-tail food word is rare, but its context is not scarce.

Frames regularise the context (different wordings, one situation, a food role). Test: hide thesaurus entries,
anchor passages on the frame-evoking verb instead of the food word, and see whether the frame's food role
(Step C) finds the hidden word. The thesaurus is the check, on a different dimension from the context.
Corpus: recipe/household works. Plan: plans/steps/LONG_TAIL.md.

    uv run python scripts/long_tail_food.py select              # hidden entries + passages, no LLM
    uv run python scripts/long_tail_food.py annotate --limit 20 # dry run
    uv run python scripts/long_tail_food.py annotate            # all passages (local Ollama), resumable
    uv run python scripts/long_tail_food.py report
"""

from __future__ import annotations

import argparse
import json
import random
import re
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from data_io import resolve
from data_io.jsonl_io import save_semi_structured
from scripts.build_colonial_kwic import AMBIGUOUS_FUNCTION_WORDS, build_term_pattern
from trifecta_annotation.adapters.food_snippets import DEFAULT_KWIC_CONTEXT_RADIUS as R
from trifecta_annotation.clear_frame_examples import term_allowed
from trifecta_annotation.eval import STEP_C_FIELDS
from trifecta_annotation.frame_verbs import find_frame_verbs_in_text
from trifecta_annotation.schemas import KwicInput, TrifectaFrame
from trifecta_annotation.text_regime import _WORK_REGIME, TextRegime
from trifecta_annotation.vocabulary import alt_label_index, load_food_terms

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "evidence" / "long_tail_food"
SCRIPT = "scripts/long_tail_food.py"
INPUTS, ANNOTATIONS = "long_tail_step1_inputs", "long_tail_step1_annotations"
REGIME = TextRegime.RECIPE_PRACTICE
SEED = 20261203
BANDS = [(1, 9, "<10"), (10, 99, "10–99"), (100, 999, "100–999"), (1000, 10**9, "≥1000")]
PER_BAND = 15
PER_ENTRY = 5
FOOD_ROLES = {"COOKING_CREATION_Food_Product", "CURE_Food_Treatment", "INGESTION_Food_Patient", "PR_Food_Patient"}
SKIP_VERB_FLAGS = {"ambiguous", "no-frame", "aux-ambiguous"}
# DBNL works called RECIPE_PRACTICE by hand; Nederlands displegtigheden is marked REVIEW there (ceremonies, not recipes)
DBNL_DOUBTFUL = {"alke003nede01_01"}


def _texts() -> list[tuple[str, str, str, str | None, str]]:
    """(source_path, title, corpus, year, text) for the recipe/household works."""
    from scripts.indies_names_dbnl import plain
    from scripts.run_indies_harvest import REGIME as INDIES_REGIME
    from scripts.run_indies_harvest import sources

    out = [(sp, title, corpus, str(year) if year else None, text) for sp, title, year, corpus, text in sources()
           if INDIES_REGIME.get(title, REGIME) == REGIME]
    stems = [k for k, v in _WORK_REGIME.items() if v == REGIME and k not in DBNL_DOUBTFUL]
    with zipfile.ZipFile(resolve("dbnl_xml")) as z:
        names = {Path(n).stem: n for n in z.namelist()}
        for stem in stems:
            if stem in names:
                out.append((f"{stem}.xml", stem, "dbnl_recipe", None, plain(z.read(names[stem]).decode("utf-8", "replace"))))
    return out


def entry_labels(canonical: dict[str, str], entries) -> tuple[set[str], re.Pattern[str]]:
    """Every label (preferred and alternative) of the given entries, and a pattern matching any of them.
    Hiding a whole entry means all of these: a hidden word must not stay visible as one of its variants."""
    labels = {t for t, c in canonical.items() if c in entries}
    alt = "|".join(sorted(map(re.escape, labels), key=len, reverse=True))
    return labels, re.compile(rf"\b({alt})\b", re.I)


def _band(n: int) -> str:
    return next(lab for lo, hi, lab in BANDS if lo <= n <= hi)


def select() -> None:
    """Pick hidden entries per frequency band and build verb-anchored passages. No LLM."""
    if Path(resolve(INPUTS)).exists():
        raise SystemExit(f"{INPUTS} exists; move it aside to rebuild")
    t0 = time.monotonic()
    terms = load_food_terms()
    canonical = alt_label_index(terms)
    labels = {t: c for t, c in canonical.items() if len(t) >= 4 and t not in AMBIGUOUS_FUNCTION_WORDS}
    pattern = build_term_pattern({t: t for t in labels})
    texts = _texts()
    print(f"{len(texts)} recipe/household works, {sum(len(t[4]) for t in texts):,} characters", flush=True)

    occ = defaultdict(list)  # canonical -> [(text index, offset, surface)]
    for i, (_, title, _, _, text) in enumerate(texts):
        for m in pattern.finditer(text):
            c = labels.get(m.group(0).lower())  # None for OCR 'İ' etc., whose lowercase gains a combining dot
            if c:
                occ[c].append((i, m.start(), m.group(0)))
        print(f"  counted {i + 1}/{len(texts)}: {title[:50]!r} ({(time.monotonic() - t0) / 60:.1f} min)", flush=True)

    rng = random.Random(SEED)
    by_band = defaultdict(list)
    for c, hits in occ.items():
        if term_allowed(c, REGIME):
            by_band[_band(len(hits))].append(c)
    hidden = {}
    for _, _, lab in BANDS:
        pool = sorted(by_band[lab])
        for c in rng.sample(pool, min(PER_BAND, len(pool))):
            hidden[c] = lab
    hidden_labels, hidden_re = entry_labels(canonical, hidden)
    print(f"hidden: {len(hidden)} entries, {len(hidden_labels)} labels; per band "
          f"{dict(Counter(hidden.values()))}", flush=True)

    verbs = []  # per text: verb hits usable as anchors
    for i, (_, _, _, _, text) in enumerate(texts):
        verbs.append([h for h in find_frame_verbs_in_text(text) if not SKIP_VERB_FLAGS & set(h.flags)])
    print(f"{sum(map(len, verbs)):,} frame-verb anchors ({(time.monotonic() - t0) / 60:.1f} min)", flush=True)

    def row(i: int, v, kind: str, entry: str = "", surface: str = "") -> dict:
        sp, title, corpus, year, text = texts[i]
        a, b = max(0, v.start - R), min(len(text), v.end + R)
        return dict(record_id=f"{sp}__lt1__{v.start}__{v.verb}", corpus=corpus, target_word=v.verb,
                    context_text=text[a:b], source_path=sp, title=title, date=year, text_regime=REGIME.value,
                    discovery_verb=v.lemma or v.verb, frame_hint=v.frame.value, target_char_offset=v.start - a,
                    kwic_mode="long_tail_verb_anchor", lt_kind=kind, lt_entry=entry, lt_surface=surface,
                    lt_band=hidden.get(entry, ""))

    rows, used = [], set()
    for c in sorted(hidden):
        cands = []
        for i, off, surface in occ[c]:
            near = [v for v in verbs[i] if abs(v.start - off) <= R - len(surface) and (i, v.start) not in used]
            if near:
                cands.append((i, min(near, key=lambda v: abs(v.start - off)), surface))
        for i, v, surface in (rng.sample(cands, PER_ENTRY) if len(cands) > PER_ENTRY else cands):
            if (i, v.start) not in used:
                used.add((i, v.start))
                rows.append(row(i, v, "hidden", c, surface))
    n_pos = len(rows)
    # controls: same verbs, no hidden label anywhere in the window
    pool = defaultdict(list)
    for i, vs in enumerate(verbs):
        for v in vs:
            if (i, v.start) not in used:
                pool[(v.lemma or v.verb).lower()].append((i, v))
    for r in list(rows):
        cands = pool.get(r["discovery_verb"].lower(), [])
        rng.shuffle(cands)
        while cands:
            i, v = cands.pop()
            text = texts[i][4]
            if not hidden_re.search(text[max(0, v.start - R):v.end + R]):
                used.add((i, v.start))
                rows.append(row(i, v, "control"))
                break
    print(f"{n_pos} passages with a hidden entry, {len(rows) - n_pos} control passages "
          f"({(time.monotonic() - t0) / 60:.1f} min)", flush=True)
    covered = Counter(r["lt_band"] for r in rows if r["lt_kind"] == "hidden")
    reach = Counter(hidden[r["lt_entry"]] for r in {r["lt_entry"]: r for r in rows if r["lt_kind"] == "hidden"}.values())
    print(f"passages per band {dict(covered)}; entries with a passage per band {dict(reach)}", flush=True)
    out = save_semi_structured(rows, logical_name=INPUTS, parent_sources=["dbnl_xml", "colonial_books_ocr"],
                               description="Long tail step 1: verb-anchored passages with/without a hidden entry",
                               script=SCRIPT)
    print(f"wrote {len(rows)} rows -> {out}", flush=True)


# Test-only ingredient role (Rik, 4 Dec): COOKING_CREATION has no ingredient role (Food_Product is the dish), so a
# hidden ingredient could never be "found". Asked after the frame, for the action of the anchoring verb; production
# Step C is unchanged.
FOODS_PROMPT = (
    "You are annotating historical Dutch food texts. The frame {frame} is evoked by the verb '{verb}'. "
    "List every food or ingredient that this action handles: what is cooked, cut, mixed, added, preserved, eaten "
    "or used as a remedy in it. Copy each item exactly as written in the context (same spelling, same inflection), "
    "one item per entry, without articles or quantities. Never translate, normalise or add foods that are not in "
    "the context. Return an empty list if the action handles no food."
)


def _foods_handled(verb: str, frame: str, context: str, client) -> list[str]:
    from pydantic import BaseModel

    from trifecta_annotation.llm import structured_completion

    class FoodsHandled(BaseModel):
        foods: list[str]

    res = structured_completion(FoodsHandled, system_prompt=FOODS_PROMPT.format(frame=frame, verb=verb),
                                user_prompt=f"Verb: {verb}\nContext: {context}", client=client)
    return [f.strip() for f in res.foods if f and f.strip()]


def annotate(limit: int | None) -> None:
    """Verb-first A(lexicon)→B→C per passage; append, resumable; stop after 10 consecutive errors."""
    from trifecta_annotation.client import make_instructor_client
    from trifecta_annotation.pipeline_verb import annotate_record_verb_first

    rows = [json.loads(l) for l in open(resolve(INPUTS), encoding="utf-8")]
    rows = [r for r in rows if "record_id" in r]
    out = Path(resolve(ANNOTATIONS))
    done = set()
    if out.exists():
        for l in open(out, encoding="utf-8"):
            r = json.loads(l)
            if not r.get("error"):
                done.add(r["provenance"]["record_id"])
    todo = [r for r in rows if r["record_id"] not in done][:limit]
    print(f"{len(done)} done, {len(todo)} to annotate", flush=True)
    client = make_instructor_client()
    fields = set(KwicInput.model_fields)
    t0, errors = time.monotonic(), 0
    with open(out, "a", encoding="utf-8") as fh:
        for k, r in enumerate(todo, 1):
            inp = KwicInput.model_validate({f: v for f, v in r.items() if f in fields})
            try:
                rec = annotate_record_verb_first(inp, client=client).model_dump(mode="json")
                frame = (rec.get("step_b") or {}).get("selected_frame")
                if frame and frame != "NONE" and not rec.get("dropped"):
                    rec["lt_foods"] = _foods_handled(inp.target_word, frame, inp.context_text, client)
                errors = 0
            except Exception as exc:  # noqa: BLE001 — one bad row must not end the run
                rec = {"provenance": {"record_id": inp.record_id}, "error": str(exc)}
                errors += 1
            rec["lt"] = {f: r[f] for f in ("lt_kind", "lt_entry", "lt_surface", "lt_band")}
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            if errors >= 10:
                raise SystemExit("10 consecutive errors; is the server up?")
            if k % 25 == 0 or k == len(todo):
                el = time.monotonic() - t0
                print(f"  {k}/{len(todo)} rows, {el / k:.1f} s/row, ~{(len(todo) - k) * el / k / 60:.0f} min left",
                      flush=True)


# --- evaluation -------------------------------------------------------------------------------------------------

def _roles(rec: dict) -> list[str]:
    c = rec.get("step_c") or {}
    return [str(c[f]).strip() for f in FOOD_ROLES if c.get(f) and str(c[f]).strip()]


def _evaluate() -> tuple[pd.DataFrame, dict]:
    canonical = alt_label_index(load_food_terms())
    by_entry = defaultdict(set)
    for t, c in canonical.items():
        by_entry[c].add(t)
    rows = []
    for l in open(resolve(ANNOTATIONS), encoding="utf-8"):
        rec = json.loads(l)
        if rec.get("error"):
            continue
        p, lt = rec["provenance"], rec["lt"]
        frame = ((rec.get("step_b") or {}).get("selected_frame")) or ("dropped" if rec.get("dropped") else "")
        roles, foods = _roles(rec), rec.get("lt_foods") or []
        ctx = p["context_text"].lower()
        hit = lambda vals: bool(lt["lt_entry"]) and any(
            re.search(rf"\b{re.escape(t)}\b", " | ".join(vals).lower()) for t in by_entry[lt["lt_entry"]])
        found_role, found_ing = hit(roles), hit(foods)
        found = found_role or found_ing
        fillers = list(dict.fromkeys(
            [f for r in roles for f in re.split(r"\s*(?:,|;| en | ende | of )\s*", r) if f.strip()] + foods))
        rows.append(dict(record_id=p["record_id"], kind=lt["lt_kind"], entry=lt["lt_entry"], surface=lt["lt_surface"],
                         band=lt["lt_band"], verb=p["target_word"], frame=frame, roles=" | ".join(roles),
                         role_filled=bool(roles or foods), found=found, found_role=found_role, found_ing=found_ing,
                         foods=" | ".join(foods),
                         invented=any(f.lower() not in ctx for f in fillers),
                         fillers=fillers, context=p["context_text"], title=p.get("title") or p.get("source_path")))
    return pd.DataFrame(rows), canonical


def report() -> None:
    d, canonical = _evaluate()
    OUT.mkdir(parents=True, exist_ok=True)
    known = set(canonical)
    h, c = d[d.kind == "hidden"], d[d.kind == "control"]
    order = [lab for _, _, lab in BANDS]
    per_band = (h.groupby("band").agg(entries=("entry", "nunique"), passages=("record_id", "size"),
                                      framed=("frame", lambda s: float((~s.isin(["NONE", "dropped", ""])).mean())),
                                      role_filled=("role_filled", "mean"), found_role=("found_role", "mean"),
                                      found_ing=("found_ing", "mean"), found=("found", "mean"))
                .reindex(order))
    ent = h.groupby(["band", "entry"]).found.any().groupby("band").mean().reindex(order)
    per_band["entries_found"] = ent
    # control fillers: known food, or outside the vocabulary (candidates for Rik)
    cand = []
    for r in c.itertuples():
        for f in r.fillers:
            fl = f.lower().strip(" .")
            if not fl:
                continue
            cand.append(dict(filler=f, in_vocabulary=fl in known, in_passage=fl in r.context.lower(), verb=r.verb,
                             frame=r.frame, title=r.title, context=r.context, rik_food=""))
    cand = pd.DataFrame(cand)
    if not cand.empty:
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
        clean = lambda v: ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v
        cand[~cand.in_vocabulary].sort_values(["in_passage", "filler"], ascending=[False, True]).map(clean).to_excel(
            OUT / "candidates.xlsx", index=False)

    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def kw(ctx, word):
        s = esc(re.sub(r"\s+", " ", ctx))
        return re.sub(rf"(?i)\b({re.escape(esc(word))})\b", r"<mark>\1</mark>", s, count=1) if word else s

    def examples(df, n=4):
        rng = random.Random(SEED)
        pick = df.iloc[sorted(rng.sample(range(len(df)), min(n, len(df))))] if len(df) else df
        return "".join(f"<li><span class=src>{esc(r.title)[:60]} · verb <b>{esc(r.verb)}</b> · {esc(r.frame)} · "
                       f"food role: <i>{esc(r.roles) or '—'}</i> · ingredients: <i>{esc(r.foods) or '—'}</i></span>{kw(r.context, r.surface)}</li>"
                       for r in pick.itertuples())

    band_rows = "".join(
        f"<tr><td>{b}</td><td class=num>{int(r.entries) if pd.notna(r.entries) else 0}</td>"
        f"<td class=num>{int(r.passages) if pd.notna(r.passages) else 0}</td><td class=num>{r.framed:.0%}</td>"
        f"<td class=num>{r.role_filled:.0%}</td><td class=num>{r.found_role:.0%}</td><td class=num>{r.found_ing:.0%}</td>"
        f"<td class=num><b>{r.found:.0%}</b></td><td class=num>{r.entries_found:.0%}</td></tr>"
        for b, r in per_band.fillna(0).iterrows())
    ctl_known = cand.in_vocabulary.mean() if len(cand) else 0
    ctl_inv = (~cand.in_passage).mean() if len(cand) else 0
    css = (":root{color-scheme:light dark}body{font:15px/1.5 system-ui,-apple-system,'Segoe UI',sans-serif;"
           "margin:0;padding:32px max(24px,calc(50% - 520px));background:Canvas;color:CanvasText}"
           "h2{margin-top:32px}table{border-collapse:collapse;width:100%;font-size:14px}"
           "th,td{text-align:left;padding:5px 8px;border-bottom:1px solid #8884}.num{text-align:right;"
           "font-variant-numeric:tabular-nums}.src{display:block;font-size:12px;opacity:.75}li{margin:6px 0;font-size:13.5px}"
           "mark{background:#fff1b8;color:#191919;padding:0 2px}.note{opacity:.75;font-size:13.5px}")
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Long tail, step 1</title><style>{css}</style><body>
<h1>Long tail, step 1: does the frame's food role find hidden words?</h1>
<p class=note>{pd.Timestamp.today():%d %b %Y}. Recipe/household works. {len(set(h.entry))} thesaurus entries hidden (whole
entries), {PER_BAND} per frequency band; passages anchored on the frame-evoking verb, not the food word; verb-first
A(lexicon)→B→C on local Ollama. "Found" = a label of the hidden entry appears in a food role
({", ".join(sorted(FOOD_ROLES))}).</p>
<h2>Per frequency band (occurrences in these works)</h2>
<table><tr><th>band</th><th class=num>entries</th><th class=num>passages</th><th class=num>frame ≠ NONE</th>
<th class=num>any food filled</th><th class=num>found: frame food role</th><th class=num>found: ingredient role</th>
<th class=num>found: either (passages)</th><th class=num>entries found at least once</th></tr>{band_rows}</table>
<p class=note>"Frame food role" is production Step C (for COOKING_CREATION that is the dish). "Ingredient role" is a
test-only question asked after the frame: which foods does the verb's action handle, copied as written.</p>
<p class=note>Baseline from the routed run (anchored on the food word, bands from the DBNL census): target in food role
42% (&lt;10) to 24% (&gt;10k); about half of food roles empty.</p>
<h2>Control passages (same verbs, no hidden entry)</h2>
<p>{len(c)} passages, {len(cand)} food-role fillers: {ctl_known:.0%} in the vocabulary, {ctl_inv:.0%} not in the passage
(invented or paraphrased). The fillers outside the vocabulary are in <code>candidates.xlsx</code> for reading
(column <code>rik_food</code>).</p>
<h2>Found</h2><ul>{examples(h[h.found])}</ul>
<h2>Missed (frame found, foods filled with something else)</h2><ul>{examples(h[~h.found & h.role_filled])}</ul>
<h2>Missed (no food filled)</h2><ul>{examples(h[~h.role_filled])}</ul>
<p class=note>Source: <code>{SCRIPT}</code>; plan <code>plans/steps/LONG_TAIL.md</code>.</p></body></html>"""
    (OUT / "step1.html").write_text(html, encoding="utf-8")
    print(per_band.round(2).to_string())
    print(f"controls: {len(c)} passages, {len(cand)} fillers, in vocabulary {ctl_known:.0%}, not in passage {ctl_inv:.0%}")
    print(f"wrote {OUT / 'step1.html'}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["select", "annotate", "report"])
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    if a.command == "select":
        select()
    elif a.command == "annotate":
        annotate(a.limit)
    else:
        report()


if __name__ == "__main__":
    main()
