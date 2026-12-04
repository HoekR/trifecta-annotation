#!/bin/zsh
# Weekend job (Rik, 4 Dec 2026): re-run the gold evaluation on the repaired gold, keep the old gold for comparison.
# Waits until the scratch disk is back and the model answers; never mounts or repairs a disk.
# Logs: logs/gold_reeval_{wait,run,progress,eval}.log. Plan: plans/steps/GOLD_INGR_FIX.md
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "${0:A:h}/.."
PY=.venv/bin/python
say_() { echo "$(date '+%a %H:%M') $1"; osascript -e "display notification \"$1\" with title \"Gold re-eval\"" >/dev/null 2>&1; }
r() { $PY -c "from data_io import resolve; print(resolve('$1'))" 2>/dev/null; }
disk_ok() {
  timeout 15 ls "$HOME/.ollama/models/manifests" >/dev/null 2>&1 || return 1
  G=$(timeout 30 $PY -c "from data_io import resolve; print(resolve('trifecta_gold_csv'))" 2>/dev/null) || return 1
  [[ -f "$G" ]] && pmset -g batt | grep -q "AC Power"
}
model_ok() { timeout 180 curl -sf localhost:11434/api/chat -d '{"model":"qwen2.5-coder:latest","stream":false,"options":{"num_predict":1},"messages":[{"role":"user","content":"hi"}]}' >/dev/null 2>&1; }

say_ "waiting for the scratch disk, AC power and the model; checking every minute"
n=0
until disk_ok && { curl -sf -m3 localhost:11434/api/version >/dev/null || { open -a Ollama; sleep 20; }; model_ok; }; do
  sleep 60; (( ++n % 60 == 0 )) && say_ "still waiting ($((n/60)) h)"
done
say_ "disk and model ready: preparing"

# 1. keep the old gold, eval inputs and predictions (copies; originals untouched except gold_eval_inputs, rebuilt below)
OLDPQ=$(r trifecta_gold_pre_ingr_fix)
if [[ ! -f "$OLDPQ" ]]; then
  $PY -c "
from data_io import resolve
from trifecta_annotation.gold_io import import_gold_csv
a, p, j = import_gold_csv(input_logical=None, input_path=resolve('trifecta_gold_csv_pre_ingr_fix'),
    output_logical='trifecta_gold_pre_ingr_fix', output_jsonl_logical='trifecta_gold_jsonl_pre_ingr_fix',
    script='scripts/run_gold_reeval.sh')
print(f'old gold: {len(a)} rows -> {p}')" || { say_ "PROBLEM: could not rebuild old gold"; exit 1; }
fi
for pair in "gold_eval_inputs gold_eval_inputs_pre_ingr_fix" "gold_predictions gold_predictions_pre_ingr_fix"; do
  src=$(r ${pair% *}); dst=$(r ${pair#* })
  [[ -f "$src" && ! -f "$dst" ]] && cp -p "$src" "$dst" && echo "kept $src -> $dst"
done

# 2. eval inputs from the repaired gold, then the full cascade (resumable)
$PY scripts/rebuild_gold_eval_inputs.py || { say_ "PROBLEM: rebuild_gold_eval_inputs failed"; exit 1; }
OUT=$(r gold_predictions_post_ingr_fix)
before=$( [[ -f "$OUT" ]] && wc -l < "$OUT" || echo 0 )
say_ "starting the cascade on the repaired gold at $before rows"
nohup uv run python scripts/run_progress.py --inputs gold_eval_inputs --output gold_predictions_post_ingr_fix \
  --process "trifecta-batc[h].*gold_predictions_post_ingr_fix" --every 60 --title "Gold re-eval" >> logs/gold_reeval_progress.log 2>&1 &
# no keep/drop sieve: the old predictions predate it, so the comparison stays clean
caffeinate -is uv run trifecta-batch --model qwen2.5-coder:latest --input-logical gold_eval_inputs \
  --output-logical gold_predictions_post_ingr_fix --resume --no-step-a-sieve --description "gold re-eval after INGR repair"
rc=$?

# 3. compare: new/old predictions against new/old gold
{
  for g in trifecta_gold trifecta_gold_pre_ingr_fix; do
    for p in gold_predictions_post_ingr_fix gold_predictions_pre_ingr_fix; do
      echo "===== gold=$g  predictions=$p ====="
      uv run trifecta-eval --gold $g --predictions $p
    done
  done
} > logs/gold_reeval_eval.log 2>&1
say_ "done (batch exit $rc): evals in logs/gold_reeval_eval.log"
