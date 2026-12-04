"""Repair gold rows that the INCEpTION import made INGESTION because of INGR_* (Ingredients) labels (4 Dec 2026).

The import treated `INGR_Material_LU` as an INGESTION trigger (fixed in `adapters/inception_tsv.py`). This script
re-labels the affected gold rows (INCEpTION imports with frame INGESTION) from four independent sources:

  - rederived: the human INCEpTION layers, re-inferred with the fixed import code;
  - agent_a, agent_b: two Claude agents labelling from context and the guidelines (files written by the agents);
  - ollama_qwen, ollama_gemma: local models (qwen2.5-coder, gemma3:4b) with the same instructions.

Subcommands:
  prepare   rows to relabel + rederived frames -> SCRATCH/gold_ingr_fix/rows.jsonl, rederived.jsonl
  ollama    local-model labels -> <name>.jsonl (resumable; --model, --name)
  compare   agreement table + decisions -> docs/evidence/gold_ingr_fix/compare.md, decisions.csv
  apply     write corrected gold_labelling.csv (backup first) and re-import gold parquet/jsonl

Run: env -u VIRTUAL_ENV uv run python scripts/fix_gold_ingr.py prepare
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path

import pandas as pd
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

from trifecta_annotation.adapters import inception_tsv as it  # noqa: E402

GOLD_CSV = "trifecta_gold_csv"
WORK = Path(resolve(GOLD_CSV)).parent / "gold_ingr_fix"
EVIDENCE = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "gold_ingr_fix"
NL_ZIP = Path(resolve(GOLD_CSV)).parent / "inception_dutch_download_20260703.zip"
EN_ROOT = Path(resolve(GOLD_CSV)).parent / "inception_en" / "export_20261014"
FRAMES = ["COOKING_CREATION", "CURE", "INGESTION", "PRESERVING", "NONE"]
STEP_C = {
    "COOKING_CREATION": ["COOKING_CREATION_Method", "COOKING_CREATION_Process", "COOKING_CREATION_Food_Product"],
    "CURE": ["CURE_Affliction", "CURE_Food_Treatment"],
    "INGESTION": ["INGESTION_Context", "INGESTION_Ingestor", "INGESTION_Manner", "INGESTION_Food_Patient",
                  "INGESTION_Purpose"],
    "PRESERVING": ["PR_Technique", "PR_Medium", "PR_Food_Patient"],
    "NONE": [],
}
INSTRUCTIONS = """You relabel one food mention in a historical (Dutch or English) food text.

Choose the frame that the context evokes FOR THE TARGET FOOD, through a word that expresses the action
(the lexical unit, usually a verb or action noun in the context):
- COOKING_CREATION: preparing or manipulating food: cooking, boiling, baking, mixing, cutting, making a dish
  (also when the text is a remedy recipe, if the passage is about making it).
- CURE: the food functions as treatment for an affliction (heals, helps against, is good for ...).
- INGESTION: someone eats, drinks or consumes it (eat, drink, serve to be eaten, take a spoonful of ...).
- PRESERVING: keeping food from decay: salting, pickling, drying, smoking, preserving in sugar.
- NONE: no such action involves the target (e.g. a bare ingredient list, a title, a mention without action).

Being an ingredient of something is NOT ingestion. A food listed or added as an ingredient while cooking is
COOKING_CREATION if a preparation word governs it; NONE if no action word is present.

lexical_unit: the word(s) in the context that evoke the frame, copied exactly; empty for NONE. Never the target
food itself.
Roles (copy spans from the context, empty string if not stated):
- COOKING_CREATION: Method (how), Process (the step/technique), Food_Product (the dish being made).
- CURE: Affliction, Food_Treatment.
- INGESTION: Context, Ingestor (who eats), Manner, Food_Patient (what is consumed), Purpose.
- PRESERVING: Technique, Medium, Food_Patient.
"""


class Label(BaseModel):
    frame: str
    lexical_unit: str = ""
    roles: dict[str, str] = {}


def _rows() -> pd.DataFrame:
    d = pd.read_csv(resolve(GOLD_CSV), low_memory=False)
    return d[(d.selected_frame == "INGESTION") & d.record_id.astype(str).str.startswith("inception")]


def _raw_index() -> dict[tuple, tuple]:
    """(doc_slug, annotator_slug, sentence_id, begin) -> (sentence, token) over the NL zip and EN export."""
    tmp = WORK / "raw_nl"
    if not tmp.exists():
        with zipfile.ZipFile(NL_ZIP) as z:
            z.extractall(tmp)
    idx = {}
    for root in (tmp, EN_ROOT):
        for f in sorted(root.rglob("*.tsv")):
            doc, ann = it._slug(f.parent.name), it._slug(f.stem)
            for s in it.parse_webanno_tsv(f):
                for t in s.tokens:
                    idx.setdefault((doc, ann, s.sentence_id, t.begin), (s, t))
    return idx


def prepare() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    rows = _rows()
    idx = _raw_index()
    print(f"{len(rows)} rows to relabel; raw index {len(idx):,} tokens", flush=True)
    out, red, miss = [], [], 0
    for r in rows.itertuples():
        p = str(r.record_id).split("__")
        key = None
        if len(p) >= 5 and p[3].startswith("s"):
            try:
                key = (p[1], p[2], int(p[3][1:]), int(p[4]))
            except ValueError:
                key = None
        hit = idx.get(key) if key else None
        # full raw sentence as context (the old parser kept only the last line of a multi-line sentence)
        out.append(dict(record_id=r.record_id, target_word=r.target_word,
                        context_text=hit[0].text if hit else r.context_text))
        if hit is None:
            miss += 1
            red.append(dict(record_id=r.record_id, frame=None, lexical_unit="", roles={}))
            continue
        s, t = hit
        fr = it._infer_frame(s, t)
        roles = it._collect_step_c(s, fr) if fr.value != "NONE" else {}
        red.append(dict(record_id=r.record_id, frame=fr.value, lexical_unit=it._frame_lu_surface(s, fr) or "",
                        roles=roles))
    for name, data in (("rows.jsonl", out), ("rederived.jsonl", red)):
        with open(WORK / name, "w") as fh:
            for x in data:
                fh.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(f"wrote {WORK/'rows.jsonl'}; rederived: {Counter(x['frame'] for x in red)}; not found in raw: {miss}",
          flush=True)


def ollama(model: str | None, name: str, rows_file: str = "rows.jsonl") -> None:
    from trifecta_annotation.llm import structured_completion

    out = WORK / f"{name}.jsonl"
    done = {json.loads(line)["record_id"] for line in open(out)} if out.exists() else set()
    rows = [json.loads(line) for line in open(WORK / rows_file)]
    t0, n = time.monotonic(), 0
    with open(out, "a") as fh:
        for r in rows:
            if r["record_id"] in done:
                continue
            user = f"Target food: {r['target_word']}\nContext: {r['context_text']}"
            try:
                lab = structured_completion(Label, system_prompt=INSTRUCTIONS, user_prompt=user, model=model)
                rec = dict(record_id=r["record_id"], **lab.model_dump())
            except Exception as e:  # noqa: BLE001
                rec = dict(record_id=r["record_id"], frame=None, lexical_unit="", roles={}, error=str(e)[:200])
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            n += 1
            if n % 25 == 0:
                el = time.monotonic() - t0
                print(f"  {n}/{len(rows) - len(done)} rows, {el / n:.1f} s/row", flush=True)
    print(f"ollama done: {n} new rows -> {out}", flush=True)


def _load(name: str) -> dict[str, dict]:
    """Labels from <name>; a <stem>_v2.jsonl (relabel of the rows whose context was repaired) overrides them."""
    out = {}
    for p in (WORK / name, WORK / name.replace(".jsonl", "_v2.jsonl")):
        if not p.exists():
            continue
        for line in open(p):
            x = json.loads(line)
            f = (x.get("frame") or "").strip().upper() or None
            out[x["record_id"]] = dict(x, frame=f)
    return out


SOURCES = ["rederived", "agent_a", "agent_b", "ollama_qwen", "ollama_gemma"]


def compare() -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    src = {s: _load(f"{s}.jsonl") for s in SOURCES}
    rows = [json.loads(line) for line in open(WORK / "rows.jsonl")]
    have = [s for s in SOURCES if src[s]]
    lines = [f"# INGR → INGESTION gold repair: comparison ({time.strftime('%Y-%m-%d')})", "",
             f"{len(rows)} gold rows (INCEpTION imports labelled INGESTION). Sources: {', '.join(have)}.", ""]
    lines += ["## Frame per source", "", "| frame | " + " | ".join(have) + " |", "|---|" + "---|" * len(have)]
    for f in FRAMES + [None]:
        lines.append(f"| {f or 'missing'} | " + " | ".join(
            str(sum(1 for r in rows if src[s].get(r["record_id"], {}).get("frame") == f)) for s in have) + " |")
    lines += ["", "## Pairwise frame agreement", "", "| | " + " | ".join(have) + " |", "|---|" + "---|" * len(have)]
    for a in have:
        cells = []
        for b in have:
            both = [r["record_id"] for r in rows if src[a].get(r["record_id"], {}).get("frame")
                    and src[b].get(r["record_id"], {}).get("frame")]
            agree = sum(1 for k in both if src[a][k]["frame"] == src[b][k]["frame"])
            cells.append(f"{agree / len(both):.0%} (n={len(both)})" if both else "–")
        lines.append(f"| {a} | " + " | ".join(cells) + " |")
    # decision: the two agents agree -> take it; else disagreement for Rik
    dec = []
    for r in rows:
        k = r["record_id"]
        fa, fb = src["agent_a"].get(k, {}).get("frame"), src["agent_b"].get(k, {}).get("frame")
        votes = Counter(src[s].get(k, {}).get("frame") for s in have if src[s].get(k, {}).get("frame"))
        status = "agents_agree" if fa and fa == fb else "disagree"
        dec.append(dict(record_id=k, target_word=r["target_word"], decision=fa if status == "agents_agree" else "",
                        status=status, votes=dict(votes),
                        **{f"frame_{s}": src[s].get(k, {}).get("frame") for s in have},
                        **{f"lu_{s}": src[s].get(k, {}).get("lexical_unit", "") for s in have},
                        context=r["context_text"], rik_frame=""))
    d = pd.DataFrame(dec)
    d.to_csv(EVIDENCE / "decisions.csv", index=False)
    agree = d[d.status == "agents_agree"]
    lines += ["", "## Decision rule", "",
              "Both Claude agents agree → their frame is applied. Otherwise the row goes to Rik (`decisions.csv`, "
              "column `rik_frame`). The re-derived human layers and the local model are reported as checks.", "",
              f"- agents agree: {len(agree)} rows → {agree.decision.value_counts().to_dict()}",
              f"- disagree: {(d.status == 'disagree').sum()} rows"]
    if "frame_rederived" in d:
        m = agree[agree.frame_rederived.notna()]
        lines.append(f"- of the agreed rows with a re-derived human frame, agents match it in "
                     f"{(m.decision == m.frame_rederived).mean():.0%} (n={len(m)})")
    (EVIDENCE / "compare.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines), flush=True)


def apply() -> None:
    d = pd.read_csv(EVIDENCE / "decisions.csv")
    src = {s: _load(f"{s}.jsonl") for s in ("agent_b",)}  # roles/LU from the stronger agent
    gold_path = Path(resolve(GOLD_CSV))
    backup = gold_path.with_name(f"gold_labelling.pre_ingr_fix_{time.strftime('%Y%m%d')}.csv")
    if not backup.exists():
        shutil.copy2(gold_path, backup)
    g = pd.read_csv(gold_path, low_memory=False)
    # 1. contexts: every INCEpTION row gets its full raw sentence (old parser kept only the last line)
    idx = _raw_index()
    g["context_text"] = g["context_text"].astype(object)
    nctx = 0
    for i, rid in enumerate(g.record_id.astype(str)):
        p = rid.split("__")
        if not rid.startswith("inception") or len(p) < 5 or not p[3].startswith("s"):
            continue
        try:
            hit = idx.get((p[1], p[2], int(p[3][1:]), int(p[4])))
        except ValueError:
            hit = None
        if hit and hit[0].text.strip() != str(g.at[i, "context_text"]).strip():
            g.at[i, "context_text"] = hit[0].text
            nctx += 1
    print(f"context_text repaired from raw sentences: {nctx} rows", flush=True)
    # 2. frames for the INGR-affected rows
    for col in [c for cols in STEP_C.values() for c in cols] + ["selected_frame", "lexical_unit", "notes"]:
        g[col] = g[col].astype(object)
    pos = {k: i for i, k in enumerate(g.record_id)}
    n = 0
    for r in d.itertuples():
        frame = r.rik_frame if isinstance(r.rik_frame, str) and r.rik_frame.strip() else (
            r.decision if r.status == "agents_agree" else "")
        if not frame:
            continue
        frame = frame.strip().upper()
        i = pos[r.record_id]
        a = src["agent_b"].get(r.record_id, {})
        for col in [c for cols in STEP_C.values() for c in cols]:
            g.at[i, col] = ""
        if frame == "NONE":
            g.at[i, "selected_frame"], g.at[i, "lexical_unit"] = "NONE", ""
        else:
            g.at[i, "selected_frame"] = frame
            g.at[i, "lexical_unit"] = a.get("lexical_unit", "") if a.get("frame") == frame else ""
            roles = a.get("roles") or {} if a.get("frame") == frame else {}
            for col in STEP_C[frame]:
                short = col.replace("COOKING_CREATION_", "").replace("INGESTION_", "").replace("CURE_", "").replace("PR_", "")
                g.at[i, col] = roles.get(col) or roles.get(short) or ""
        note = "INGR→INGESTION import fix 4 Dec 2026: " + ("Rik" if r.rik_frame == r.rik_frame and str(
            r.rik_frame).strip() else "agents agree")
        old = g.at[i, "notes"]
        g.at[i, "notes"] = f"{old}; {note}" if isinstance(old, str) and old else note
        n += 1
    g.to_csv(gold_path, index=False)
    print(f"updated {n} rows in {gold_path} (backup {backup})", flush=True)
    from trifecta_annotation.gold_io import import_gold_csv

    anns, pq, js = import_gold_csv(input_logical=GOLD_CSV, input_path=None, output_logical="trifecta_gold",
                                   output_jsonl_logical="trifecta_gold_jsonl", script=__file__)
    print(f"re-imported {len(anns)} gold rows -> {pq}, {js}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare")
    o = sub.add_parser("ollama")
    o.add_argument("--model", default=None)
    o.add_argument("--name", required=True, help="output stem, e.g. ollama_gemma")
    o.add_argument("--rows", default="rows.jsonl", help="input rows file in the work dir")
    sub.add_parser("compare")
    sub.add_parser("apply")
    a = ap.parse_args()
    {"prepare": prepare, "compare": compare, "apply": apply}.get(a.cmd, lambda: ollama(a.model, a.name, a.rows))()


if __name__ == "__main__":
    main()
