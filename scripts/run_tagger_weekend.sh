#!/bin/zsh
# Weekend job (Rik, 5 Dec 2026): ONE_TAGGER step 0 (reproduce the English MacBERTh baseline, paper 0.782) and the
# same recipe on English with mBERT (paper 0.748), XLM-R base and XLM-R large. Sequential (one MPS job at a time),
# resumable (tagger_cv skips folds with predictions). Log: logs/tagger_weekend.log. Plan: plans/steps/ONE_TAGGER.md
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "${0:A:h}/.."
say_() { echo "$(date '+%a %H:%M') $1"; osascript -e "display notification \"$1\" with title \"Tagger weekend\"" >/dev/null 2>&1; }
run() {
  say_ "start $1 ($2)"
  env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/tagger_cv.py --run "$1" --model "$2" ${@:3} \
    || { say_ "PROBLEM in $1 (continuing with the next run)"; return 1; }
  f="$(env -u VIRTUAL_ENV uv run --extra gijsbert python -c "from data_io import resolve; print(resolve('one_tagger'))" 2>/dev/null | tail -1)/cv5_en/$1/cv_summary.tsv"
  [[ -f "$f" ]] && say_ "done $1: $(grep -m1 -P '^OVERALL|<micro>' "$f" | head -1 | cut -c1-120)"
}
run macberth emanjavacas/MacBERTh --save-models
run mbert bert-base-multilingual-cased
run xlmr_base xlm-roberta-base
run xlmr_large xlm-roberta-large --batch-size 8 --lr 2e-5
say_ "all runs finished"
