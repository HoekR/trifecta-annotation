# INGR → INGESTION gold repair: comparison (2026-12-04)

383 gold rows (INCEpTION imports labelled INGESTION). Sources: rederived, agent_a, agent_b, ollama_qwen, ollama_gemma.

## Frame per source

| frame | rederived | agent_a | agent_b | ollama_qwen | ollama_gemma |
|---|---|---|---|---|---|
| COOKING_CREATION | 196 | 232 | 236 | 314 | 246 |
| CURE | 10 | 7 | 10 | 27 | 9 |
| INGESTION | 14 | 51 | 55 | 37 | 61 |
| PRESERVING | 7 | 0 | 10 | 3 | 53 |
| NONE | 156 | 93 | 72 | 0 | 1 |
| missing | 0 | 0 | 0 | 2 | 4 |

## Pairwise frame agreement

| | rederived | agent_a | agent_b | ollama_qwen | ollama_gemma |
|---|---|---|---|---|---|
| rederived | 100% (n=383) | 69% (n=383) | 68% (n=383) | 53% (n=381) | 45% (n=379) |
| agent_a | 69% (n=383) | 100% (n=383) | 91% (n=383) | 67% (n=381) | 58% (n=379) |
| agent_b | 68% (n=383) | 91% (n=383) | 100% (n=383) | 69% (n=381) | 62% (n=379) |
| ollama_qwen | 53% (n=381) | 67% (n=381) | 69% (n=381) | 100% (n=381) | 74% (n=377) |
| ollama_gemma | 45% (n=379) | 58% (n=379) | 62% (n=379) | 74% (n=377) | 100% (n=379) |

## Decision rule

Both Claude agents agree → their frame is applied. Otherwise the row goes to Rik (`decisions.csv`, column `rik_frame`). The re-derived human layers and the local model are reported as checks.

- agents agree: 349 rows → {'COOKING_CREATION': 222, 'NONE': 71, 'INGESTION': 50, 'CURE': 6}
- disagree: 34 rows
- of the agreed rows with a re-derived human frame, agents match it in 71% (n=349)
