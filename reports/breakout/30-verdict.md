# What the evidence says

_2026-11-03 · the honest verdict across all 20 combinations_


Configurations with 30+ trades: **20**. Clearing PF 1.0: **0**.

**No configuration clears PF 1.0.** The breakout entry has no measured edge on this corpus at any of the four resolutions.

## Target sweep — is the 2R target the problem?

The excursion data says the average trade never travels 2R in favour, so the target was swept. Gross R is before cost.

| TF | engine | target | trades | win% | grossR | costR | netR | PF |
|---|---|---|---|---|---|---|---|---|
| 1h | E4 VOLUME | 1.5R | 16585 | 42.1 | 0.050 | 0.165 | -0.115 | 0.83 |
| 1h | E4 VOLUME | 2R | 15799 | 36.9 | 0.075 | 0.166 | -0.091 | 0.87 |
| 1h | E4 VOLUME | 3R | 14875 | 31.9 | 0.107 | 0.167 | -0.059 | 0.92 |
| 1h | E5 TREND | 1.5R | 15242 | 42.3 | 0.054 | 0.163 | -0.109 | 0.84 |
| 1h | E5 TREND | 2R | 14340 | 36.9 | 0.075 | 0.164 | -0.088 | 0.88 |
| 1h | E5 TREND | 3R | 13201 | 32.2 | 0.114 | 0.164 | -0.051 | 0.93 |
| 4h | E4 VOLUME | 1.5R | 4958 | 42.4 | 0.035 | 0.084 | -0.049 | 0.91 |
| 4h | E4 VOLUME | 2R | 4835 | 39.8 | 0.041 | 0.085 | -0.044 | 0.92 |
| 4h | E4 VOLUME | 3R | 4717 | 38.4 | 0.052 | 0.085 | -0.032 | 0.94 |
| 4h | E5 TREND | 1.5R | 5872 | 42.1 | 0.024 | 0.084 | -0.060 | 0.89 |
| 4h | E5 TREND | 2R | 5674 | 39.8 | 0.035 | 0.085 | -0.049 | 0.91 |
| 4h | E5 TREND | 3R | 5497 | 38.5 | 0.054 | 0.085 | -0.031 | 0.94 |
| 1d | E4 VOLUME | 1.5R | 11100 | 40.0 | -0.005 | 0.083 | -0.088 | 0.86 |
| 1d | E4 VOLUME | 2R | 10663 | 35.2 | 0.004 | 0.084 | -0.080 | 0.88 |
| 1d | E4 VOLUME | 3R | 10156 | 31.8 | 0.033 | 0.084 | -0.051 | 0.93 |
| 1d | E5 TREND | 1.5R | 10515 | 40.9 | 0.014 | 0.085 | -0.072 | 0.89 |
| 1d | E5 TREND | 2R | 9900 | 36.0 | 0.024 | 0.086 | -0.062 | 0.91 |
| 1d | E5 TREND | 3R | 9123 | 32.8 | 0.069 | 0.086 | -0.017 | 0.98 |

Reproduce with: `node backtest/multiEngineStudy.js --only=<tf> --targetr=<R>`

## The pattern in the failures

- On average **43.4%** of stopped trades had already been at least **+0.5R in profit** before failing. The entries are often right early and the exit gives it back.
- Average MFE/MAE ratio across configurations: **1.25**. At or above 1, so the entries do see favourable excursion.
