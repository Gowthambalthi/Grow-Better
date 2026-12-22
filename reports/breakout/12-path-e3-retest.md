# Path analysis — E3 RETEST

_2026-11-03 · how far trades travel before they end_


## MFE vs MAE in R

| TF | avg MFE | avg MAE | MFE/MAE | stopped after being up 0.5R |
|---|---|---|---|---|
| 15m | 1.36 | 1.13 | 1.20 | 47.5% |
| 1h | 1.33 | 1.02 | 1.30 | 45.2% |
| 4h | 1.03 | 0.86 | 1.20 | 30.3% |
| 1d | 1.18 | 0.96 | 1.22 | 41.5% |

A ratio near or above 1 means the trade typically travels as far in your favour as against it — the entry is not the whole problem. A ratio far below 1 means you are buying into adverse movement.
