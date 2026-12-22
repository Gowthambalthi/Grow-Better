# Path analysis — E2 TIGHTBASE

_2026-11-03 · how far trades travel before they end_


## MFE vs MAE in R

| TF | avg MFE | avg MAE | MFE/MAE | stopped after being up 0.5R |
|---|---|---|---|---|
| 15m | 1.41 | 1.16 | 1.22 | 48.8% |
| 1h | 1.36 | 1.03 | 1.33 | 46.9% |
| 4h | 1.13 | 0.94 | 1.21 | 41.2% |
| 1d | 1.15 | 1.06 | 1.08 | 39.7% |

A ratio near or above 1 means the trade typically travels as far in your favour as against it — the entry is not the whole problem. A ratio far below 1 means you are buying into adverse movement.
