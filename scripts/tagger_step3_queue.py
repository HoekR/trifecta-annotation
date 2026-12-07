"""Step 3 queue (plans/steps/ONE_TAGGER.md): wait for the adapted XLM-R (scripts/dapt_xlmr.py), then run the tagger
cells one after another with scripts/tagger_joint.py. Cheap cells first, so the first answers come early:

1. adapted, English gold only       -> vs step 0's plain XLM-R base (0.781): what adaptation buys on English (~45 min)
2. adapted, Dutch gold only         -> Dutch block folds + zero-shot English (~10 min)
3. plain,   Dutch gold only         -> what adaptation buys on Dutch (~10 min)
4. adapted, joint (all four sources) -> the one model (~5 h)
5. plain,   joint                    -> adaptation on the full mix (~5 h)

Stops (with a notification) if the pretraining run dies without writing final/. A finished cell is skipped on rerun
(tagger_joint resumes per fold). Progress: flushed lines + macOS notifications.
Run: nohup caffeinate -is env -u VIRTUAL_ENV uv run --extra gijsbert python scripts/tagger_step3_queue.py \\
         >> logs/tagger_step3.log 2>&1 &
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_io import resolve  # noqa: E402
from run_progress import notify  # noqa: E402

ALL = ["en_gold", "en_bronze", "nl_gold", "nl_deepl"]
CELLS = [
    ("xlmr_dapt__en", "dapt:xlmr_base", ["en_gold"]),
    ("xlmr_dapt__nl", "dapt:xlmr_base", ["nl_gold"]),
    ("xlmr_base__nl", "xlm-roberta-base", ["nl_gold"]),
    ("xlmr_dapt__joint", "dapt:xlmr_base", ALL),
    ("xlmr_base__joint", "xlm-roberta-base", ALL),
]


def log(msg: str) -> None:
    print(f"{time.strftime('%a %H:%M:%S')} {msg}", flush=True)


def dapt_running() -> bool:
    return subprocess.run(["pgrep", "-f", "scripts/dapt_xlmr[.]py"], capture_output=True).returncode == 0


def main() -> None:
    final = Path(resolve("one_tagger")) / "dapt" / "xlmr_base" / "final" / "config.json"
    log(f"waiting for {final.parent}")
    while not final.exists():
        if not dapt_running():
            time.sleep(30)  # final/ is written just before exit; look once more
            if final.exists():
                break
            log("pretraining is not running and final/ is missing: stopped")
            notify("Step 3 queue", "pretraining died without final/: queue stopped")
            return
        time.sleep(60)
    while dapt_running():  # let it release the GPU
        time.sleep(10)
    notify("Step 3 queue", "adapted model ready: starting the tagger cells")
    script = Path(__file__).resolve().parent / "tagger_joint.py"
    for run, model, sources in CELLS:
        log(f"=== {run}: {model}, {sources}")
        t0 = time.time()
        r = subprocess.run([sys.executable, str(script), "--run", run, "--model", model, "--sources", *sources])
        mins = (time.time() - t0) / 60
        summ = Path(resolve("one_tagger")) / "joint_cv" / run / "summary.json"
        msg = summ.read_text().split('"all":')[1:3] if summ.exists() else ["no summary"]
        log(f"=== {run}: exit {r.returncode}, {mins:.0f} min; mean micro-F1 en/nl: {[m[:8] for m in msg]}")
        notify("Step 3 queue", f"{run}: exit {r.returncode}, {mins:.0f} min")
    notify("Step 3 queue", "all cells done")
    log("all cells done")


if __name__ == "__main__":
    main()
