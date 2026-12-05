"""Compare three English renderings of the Dutch thesaurus (plans/steps/TWO_SIDED_VOCAB.md, step 3).

Sources: the thesaurus's own `Eng_translation` (partial), DeepL (Rik, paid, label + bracketed context), Haiku
(blind to `Eng_translation`). Each English term is also checked against the English event vocabulary
(`event_en_food_terms`): a hit gives a candidate link to the English side with its mention count.

Inputs and the xlsx live on scratch (`two_sided_vocab`; the repo is public and the thesaurus is not); only the
summary docs/evidence/two_sided_vocab/compare.md is in the repo.
Run: env -u VIRTUAL_ENV uv run python scripts/two_sided_translate_compare.py
"""
from __future__ import annotations

import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data_io import resolve  # noqa: E402

DOCS = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "two_sided_vocab"

# Checked by hand (5 Dec 2026). Pref_label -> what is wrong. Red in the xlsx.
KNOWN_ERRORS = {
    "alantwortel": "DeepL wrong: parsnip; it is elecampane root (Inula helenium)",
    "boom-olie": "DeepL wrong: tree oil; boomolie is olive oil",
    "daoen salam": "DeepL wrong: bay leaf; it is Indonesian bay leaf / salam leaf (Syzygium polyanthum)",
    "beuling": "Haiku wrong: bleak (a fish); beuling is (blood) sausage",
    "bigge": "Haiku wrong: barley; bigge is piglet",
    "hom": "Haiku wrong: hop; hom is milt (soft roe)",
    "zwoord": "Haiku wrong: swordfish; zwoord/zwoerd is pork rind",
    "katjang": "both agree but too narrow: peanut; katjang is bean/legume in general (katjang tanah = peanut)",
}


def norm(s: object) -> str:
    """Lower case, no bracketed context, no article, singular-ish; first alternative of 'a, b' / 'a or b'."""
    if not isinstance(s, str):
        return ""
    s = re.sub(r"\[.*?\]|\(.*?\)", "", s.lower()).strip()
    s = re.split(r",|;| or |/", s)[0].strip()
    s = re.sub(r"^(a|an|the)\s+", "", s)
    return s


def singular(w: str) -> list[str]:
    out = [w]
    if w.endswith("ies"):
        out.append(w[:-3] + "y")
    if w.endswith("es"):
        out.append(w[:-2])
    if w.endswith("s"):
        out.append(w[:-1])
    return out


def _mark(xl: Path, cols: list[str]) -> None:
    """Red fill for known errors, orange for other flags; freeze the header, widen columns."""
    from openpyxl import load_workbook
    from openpyxl.styles import Font, PatternFill

    wb = load_workbook(xl)
    ws = wb.active
    red, orange = PatternFill("solid", fgColor="F4B6B6"), PatternFill("solid", fgColor="FBE3C2")
    pc = cols.index("problem") + 1
    for row in ws.iter_rows(min_row=2):
        v = row[pc - 1].value or ""
        if v:
            fill = red if v.startswith("KNOWN") else orange
            for c in row:
                c.fill = fill
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    for col, w in zip("ABCDEFGHIJKLMNOP", (9, 22, 12, 24, 22, 22, 22, 10, 10, 26, 22, 60, 16, 10, 18)):
        ws.column_dimensions[col].width = w
    wb.save(xl)


def main() -> None:
    D = Path(resolve("two_sided_vocab"))
    t = pd.read_csv(D / "thesaurus_for_translation.csv")
    deepl = [ln.rstrip("\n") for ln in (D / "deelpl_output.txt").open(encoding="utf-8")]
    assert len(deepl) == len(t), (len(deepl), len(t))
    h = pd.read_csv(D / "haiku_translation.csv")
    assert len(h) == len(t) and list(h.ID) == list(t.ID), "haiku rows out of order"
    df = pd.DataFrame({
        "ID": t.ID, "Pref_label": t.Pref_label, "Type": t.Type, "Alt_label": t.Alt_label,
        "existing": t.Eng_translation, "deepl_raw": deepl, "haiku": h.english,
        "haiku_confidence": h.confidence, "haiku_ambiguous": h.ambiguous, "haiku_note": h.note,
    })
    df["deepl"] = df.deepl_raw.map(lambda s: re.sub(r"\s*\[.*$", "", s).strip())
    for c in ("existing", "deepl", "haiku"):
        df[c + "_n"] = df[c].map(norm)

    ev = pd.read_csv(resolve("event_en_food_terms"), sep="\t", usecols=["term", "synset", "category", "total"])
    ev["term_n"] = ev.term.astype(str).str.lower().str.strip()
    evd = ev.drop_duplicates("term_n").set_index("term_n")

    def link(w: str) -> tuple[str | None, int | None]:
        for c in singular(w) if w else []:
            if c in evd.index:
                return c, int(evd.at[c, "total"])
        return None, None

    for c in ("existing", "deepl", "haiku"):
        hits = df[c + "_n"].map(link)
        df[c + "_event_term"] = hits.map(lambda x: x[0])
        df[c + "_event_n"] = hits.map(lambda x: x[1])

    def squash(w: str) -> set[str]:
        return {re.sub(r"[\s\-’']", "", x) for x in singular(w)}

    def synset(w: str) -> str | None:
        for c in singular(w) if w else []:
            if c in evd.index and isinstance(evd.at[c, "synset"], str):
                return evd.at[c, "synset"]
        return None

    alt = {frozenset("jg"), frozenset("ck"), frozenset("iy")}

    def variant(a: str, b: str) -> bool:
        """Spelling variants, word by word (Rik: cadiz/cadix is a variant, not a difference): same number of words,
        each pair equal, or >= 0.8 similar with the same first letter (or j/g, c/k, i/y). white/tea stays different."""
        wa, wb = a.split(), b.split()
        if len(wa) != len(wb):
            return False
        for x, y in zip(wa, wb):
            if x == y or set(singular(x)) & set(singular(y)):
                continue
            if not (x[0] == y[0] or frozenset((x[0], y[0])) in alt) or SequenceMatcher(None, x, y).ratio() < 0.8:
                return False
        return True

    def same(a: str, b: str) -> bool:
        """Equal up to case, plural, spaces/hyphens (red currant = redcurrant), spelling variant, or the same
        WordNet synset."""
        if not (a and b):
            return False
        if squash(a) & squash(b) or variant(a, b):
            return True
        sa, sb = synset(a), synset(b)
        return sa is not None and sa == sb

    df["deepl_eq_haiku"] = [same(a, b) for a, b in zip(df.deepl_n, df.haiku_n)]
    df["deepl_eq_existing"] = [same(a, b) if b else None for a, b in zip(df.deepl_n, df.existing_n)]
    df["haiku_eq_existing"] = [same(a, b) if b else None for a, b in zip(df.haiku_n, df.existing_n)]

    def status(r: pd.Series) -> str:
        if r.deepl_eq_haiku and (r.existing_n == "" or r.deepl_eq_existing):
            return "agree"
        if r.deepl_eq_haiku:
            return "DeepL+Haiku vs existing"
        if r.existing_n and r.deepl_eq_existing:
            return "Haiku odd one out"
        if r.existing_n and r.haiku_eq_existing:
            return "DeepL odd one out"
        return "all differ" if r.existing_n else "DeepL vs Haiku"

    df["status"] = df.apply(status, axis=1)
    df["linked_term"] = df.apply(
        lambda r: r.deepl_event_term if r.deepl_eq_haiku and r.deepl_event_term else None, axis=1)
    df["rik_english"] = ""

    def problems(r: pd.Series) -> str:
        out = []
        if str(r.Pref_label).lower() in KNOWN_ERRORS:
            out.append("KNOWN ERROR: " + KNOWN_ERRORS[str(r.Pref_label).lower()])
        confirmed = r.status == "agree"  # the other source confirms: untranslated / low confidence is noise then
        if not confirmed and r.deepl.strip().lower() == str(r.Pref_label).strip().lower():
            out.append("DeepL left it untranslated")
        if not confirmed and str(r.haiku_confidence).lower() == "low":
            out.append("Haiku low confidence (often a guess)")
        if str(r.haiku_ambiguous).lower() == "yes":
            out.append("ambiguous word")
        if r.status == "all differ":
            out.append("all three differ")
        if isinstance(r.existing, str) and (len(r.existing.split()) >= 4 or "likely" in r.existing.lower()):
            out.append("existing translation is a gloss, not a term")
        if dup.get(r.ID, 1) > 1:
            out.append(f"duplicate ID {r.ID} in Food_terms.csv")
        return "; ".join(out)

    dup = df.ID.value_counts().to_dict()
    df["problem"] = df.apply(problems, axis=1)

    has_ex = df.existing_n != ""
    lines = [
        "# Three English renderings of the thesaurus (5 Dec 2026)", "",
        f"{len(df)} concepts; existing `Eng_translation` on {int(has_ex.sum())}. "
        "Script: `scripts/two_sided_translate_compare.py`. Plan: `plans/steps/TWO_SIDED_VOCAB.md` step 3.", "",
        "## Agreement", "", "| pair | rows | agree |", "|---|---|---|",
        f"| DeepL – Haiku | {len(df)} | {df.deepl_eq_haiku.mean():.0%} |",
        f"| DeepL – existing | {int(has_ex.sum())} | {df.loc[has_ex, 'deepl_eq_existing'].astype(bool).mean():.0%} |",
        f"| Haiku – existing | {int(has_ex.sum())} | {df.loc[has_ex, 'haiku_eq_existing'].astype(bool).mean():.0%} |",
        "", "## Status", "", "| status | rows |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in df.status.value_counts().items()],
        "", "## Found in the English event vocabulary (candidate link to the English side)", "",
        "| source | found |", "|---|---|",
        *[f"| {c} | {int(df[c + '_event_term'].notna().sum())} of {int((df[c + '_n'] != '').sum())} |"
          for c in ("existing", "deepl", "haiku")],
        f"| **DeepL and Haiku agree and found** | **{int(df.linked_term.notna().sum())}** |", "",
        "## Haiku confidence", "",
        *[f"- {k}: {v}" for k, v in df.haiku_confidence.value_counts().items()],
        f"- flagged ambiguous: {int((df.haiku_ambiguous.astype(str).str.lower() == 'yes').sum())}", "",
        "## Sample disagreements (DeepL vs Haiku)", "", "| Dutch | type | existing | DeepL | Haiku |", "|---|---|---|---|---|",
        *[f"| {r.Pref_label} | {r.Type if isinstance(r.Type, str) else ''} | {r.existing if isinstance(r.existing, str) else ''} "
          f"| {r.deepl} | {r.haiku} |" for r in df[~df.deepl_eq_haiku].head(40).itertuples()],
    ]
    (DOCS / "compare.md").write_text("\n".join(lines) + "\n")
    cols = ["ID", "Pref_label", "Type", "Alt_label", "existing", "deepl", "haiku", "haiku_confidence",
            "haiku_ambiguous", "haiku_note", "status", "problem", "linked_term", "deepl_event_n", "rik_english"]
    order = {"all differ": 0, "DeepL vs Haiku": 1, "DeepL odd one out": 2, "Haiku odd one out": 3,
             "DeepL+Haiku vs existing": 4, "agree": 5}
    df["_k"] = df.problem.str.startswith("KNOWN").map({True: 0, False: 1}) * 10 + df.status.map(order)
    out = df.sort_values("_k", kind="stable")[cols]
    xl = D / "translations_compared.xlsx"
    out.to_excel(xl, index=False)
    _mark(xl, cols)
    n_known = int(df.problem.str.startswith("KNOWN").sum())
    n_flag = int((df.problem != "").sum())
    lines.insert(lines.index("## Haiku confidence"), f"Flagged in the xlsx (`problem`): {n_flag} rows, of which {n_known} "
                 "known errors checked by hand (red); other flags orange.\n")
    (DOCS / "compare.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:32]), flush=True)


if __name__ == "__main__":
    main()
