# GijsBERT vs GloBERTise for Step A keep/drop sieve (open)

**Status:** undecided (Nov 2026). Code defaults moved toward **`emanjavacas/gysbert`**; production weights on scratch may still be **`globertise-keepdrop`** until a new train run. No commitment to replace the cascade with a single encoder model.

**Owner:** Rik  
**Related:** PLAN.md §9i (genre-routed sieve), `docs/DECISIONS.md` (sieve on Step A labels, not Step B), [TRIANGULATION.md](TRIANGULATION.md) (two-level cascade — separate design question)

---

## Question

Should the **Step A KEEP/DROP encoder** (weak `text_regime`s before LLM Step A) stay on **`globalise/GloBERTise`**, move to **`emanjavacas/gysbert`**, or stay LLM-only? Is this the same kind of model as **MacBERTh** in the English `model-eng` track?

---

## Architecture (not interchangeable)

| Track | Stack | Unit | Typical task |
|-------|--------|------|----------------|
| **MacBERTh** (`model-eng`, MaChAmp) | Token **BIO** (+ multitask FE/LU) | Token | English workshop NER / frame elements |
| **GijsBERT / GloBERTise sieve** (`train_gijsbert`) | HF **`AutoModelForSequenceClassification`** | Whole marked KWIC snippet | Binary KEEP/DROP (or 5-way frame on `trifecta_gijsbert`) |
| **A→B→C cascade** | LLM (Ollama / remote) | `KwicInput` | Steps A, B, C |

The sieve is **the same training harness** as the macro-frame **GijsBERT** classifier (`scripts/train_gijsbert.py`, `scripts/export_gijsbert.py`). It is **not** MaChAmp and not a drop-in for MacBERTh weights.

**Implication:** Training “a GLOBALISE model on cascade results” for this slot means **sequence labels from Step A** (keep/drop), not MacBERTh-style token gold — unless a separate token task is scoped later.

---

## What exists today

| Item | Location |
|------|----------|
| Labels (~40k rows) | Cascade JSONL → `scripts/export_step_a_keepdrop.py` |
| Splits | **By work** (`split_keepdrop_by_work`, 15% dev, seed 42) → `trifecta/step_a_keepdrop/{train,dev}.jsonl` |
| Trained sieve (Nov 2026) | Scratch `…/models/globertise-keepdrop/` (GloBERTise base, threshold **0.98**) |
| Wiring | `trifecta-batch` + `HfStepAKeepDropSieve`; weak regimes only |
| Code defaults (tentative) | Export/manifest base **`emanjavacas/gysbert`**; run dir **`gysbert-keepdrop/`**; `default_step_a_sieve_model_dir()` prefers gysbert, falls back to globertise |

Manifest: `trifecta_step_a_keepdrop`, `trifecta_step_a_keepdrop_models`.

---

## Open decisions

1. **Retrain on GijsBERT** (`gysbert-keepdrop`) and compare to `globertise-keepdrop` on **keep-recall by regime** (not accuracy). Sweep: `scripts/sweep_step_a_keepdrop.py`.
2. **Keep GloBERTise** for GLOBALISE alignment (shared hub with other GLOBALISE BERT experiments) vs **unify on gysbert** with the frame classifier and Step C retrieval embedder.
3. **Wider encoder role:** Step A sieve only (current) vs future **Step B pre-filter** (PLAN: deferred — 62% dev vs qwen) vs **two-level cascade** (entry purpose + sentence — TRIANGULATION T3).
4. **Handoff:** Canonical training store is **`trifecta-annotation`** manifest + exports — not `kg_mockup` (`dbnl_food_frames` is consumer output only).

---

## If we proceed (checklist)

- [ ] `uv run python scripts/export_step_a_keepdrop.py --summary` (refresh manifest `model_base` if sources changed)
- [ ] `uv run python scripts/train_step_a_keepdrop.py` → `…/gysbert-keepdrop/`
- [ ] `uv run python scripts/sweep_step_a_keepdrop.py` → update `DEFAULT_DROP_THRESHOLD` in `step_a_keepdrop.py` only if dev sweep warrants it
- [ ] `uv run python scripts/shadow_step_a_sieve.py` on held-out works (not training replay)
- [ ] Production batch: confirm `trifecta-batch` picks new dir (or `TRIFECTA_STEP_A_SIEVE_RUN=gysbert-keepdrop`)
- [ ] Record outcome in **PLAN.md §9i** and a one-line **DECISIONS.md** entry when the choice is frozen

---

## Explicit non-goals (for now)

- Replacing MaChAmp/MacBERTh English pipeline with this Dutch sieve.
- Training on Step B frame labels for the Step A sieve (lesson from `globertise-balanced-none`).
- Promising a **held-out test** split without adding a third export file (today: train + dev by work only).

---

## References

- `trifecta_annotation/step_a_keepdrop.py` — export, split, sieve loader, `DEFAULT_KEEPDROP_*`
- `docs/COMMANDS.md` §6 — export/train/sweep commands
- `docs/ANNOTATION_STRATEGY.md` — MacBERTh mentioned in FrameNet-style comparison (multiclass token), not this sieve