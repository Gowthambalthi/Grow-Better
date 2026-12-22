=== RANKING OF THE EXTERNALLY PORTED STRATEGIES — NOT the board's own engines ===
the board trades: TREND · PULLBACK · SUPPORT BOUNCE · ACCUMULATION · BREAKOUT
these rows are ported research code, measured here; none of them fires a live call

=== RANKING READ FROM data\strategy_rank_100.json ===
tape        : 100 symbols · entries 09:25-14:45 IST · risk band 0.6-3% · cost 0.1% round trip, stop fill level
rows        : 35 (the harness collapses same-source-family rows and carries the siblings as twins)

PROFITABLE (net R CI entirely above zero) : 0
POSITIVE ESTIMATE ONLY (CI spans zero)    : 0
NEGATIVE                                  : 35
NEVER FIRED / TOO THIN TO JUDGE           : 1 -> vwap_reversion

THERE IS NOTHING TO KEEP ON THIS EVIDENCE. Not one row has a net-R confidence interval above
zero, so the set of profitable strategies here is EMPTY and a "top 5" can only be the five least
unprofitable rows. That distinction is the whole point of this report: a ranked list of losses
sorted best-first is not a portfolio.

--- ranked by net mean R (top 15) ---
  #  strategy                 trades   win%   grossR   costR    netR     PF   maxDD   CI(low,high)       verdict
  1  trend_day                376   40.7    0.069   0.100  -0.031  0.943    30.1  [-0.172, 0.111]     NO_EDGE
  2  trend_day_adr           1309   42.6    0.045   0.100  -0.055  0.872    81.8  [-0.131, 0.016]     NO_EDGE
  3  zarattini_momentum      4633   23.3   -0.010   0.046  -0.056  0.618   268.2  [-0.070, -0.039]    NO_EDGE
  4  trend_day_struct         324   42.3    0.033   0.093  -0.060  0.878    23.3  [-0.205, 0.084]     NO_EDGE
  5  ai_mean_reversion       6278   42.5    0.062   0.129  -0.066  0.897   481.8  [-0.108, -0.023]    NO_EDGE
  6  trend_day_selfq         1569   42.3    0.034   0.100  -0.066  0.840   125.2  [-0.136, -0.001]    NO_EDGE
  7  trend_day_adr_struct    1171   43.1    0.023   0.095  -0.072  0.819    94.6  [-0.151, 0.005]     NO_EDGE
  8  trend_day_selfq_struct  1402   42.1    0.022   0.095  -0.073  0.809   119.1  [-0.144, -0.005]    NO_EDGE
  9  orb                    10847   43.6   -0.014   0.068  -0.082  0.801   893.3  [-0.110, -0.052]    NO_EDGE
 10  liqOrb                  6368   42.0    0.006   0.094  -0.089  0.809   570.6  [-0.124, -0.049]    NO_EDGE
 11  liqSweepOb             11178   41.4    0.001   0.096  -0.095  0.803  1070.9  [-0.121, -0.069]    NO_EDGE
 12  liquiditySweep          4682   39.3    0.026   0.125  -0.099  0.832   472.1  [-0.136, -0.063]    NO_EDGE
 13  valueGap               13931   38.2    0.003   0.113  -0.110  0.817  1545.4  [-0.139, -0.081]    NO_EDGE
 14  luxTrendBreakK2        29082   38.6   -0.011   0.106  -0.117  0.796  3401.0  [-0.136, -0.098]    NO_EDGE
 15  luxTrendBreak          28031   38.5   -0.018   0.105  -0.123  0.784  3453.1  [-0.144, -0.102]    NO_EDGE

--- the top 5 as measured, with the number that will not survive ---
  #  strategy                 netR     CI(low,high)        grossR   trade count  read as
  1  trend_day             -0.031  [-0.172, 0.111]       0.069     376       a measured LOSS
  2  trend_day_adr         -0.055  [-0.131, 0.016]       0.045    1309       a measured LOSS
  3  zarattini_momentum    -0.056  [-0.070, -0.039]     -0.010    4633       a measured LOSS
  4  trend_day_struct      -0.060  [-0.205, 0.084]       0.033     324       a measured LOSS
  5  ai_mean_reversion     -0.066  [-0.108, -0.023]      0.062    6278       a measured LOSS

The gap between #1 and #5 is 0.035R per trade. Whether that gap is a
difference or noise is what --ref answers; on this tape the spread of the point estimates is the
same size as the standard error of each one, which is the arithmetic reason a top-K cut here is a
selection and not a discovery.

=== STABILITY: same rows, 100-symbol tape vs 100-symbol tape ===
  strategy                 netR(full)  netR(ref)   dR      rank(full)  rank(ref)  move
  trend_day                 -0.031     -0.131  +0.100          1         14  -13
  trend_day_adr             -0.055     -0.130  +0.075          2         12  -10
  zarattini_momentum        -0.056     -0.070  +0.014          3          2  +1
  trend_day_struct          -0.060     -0.087  +0.027          4          4  same
  ai_mean_reversion         -0.066     -0.033  -0.033          5          1  +4
  trend_day_selfq           -0.066     -0.106  +0.040          6          8  -2
  trend_day_adr_struct      -0.072     -0.115  +0.043          7          9  -2
  trend_day_selfq_struct    -0.073     -0.089  +0.016          8          5  +3
  orb                       -0.082     -0.116  +0.034          9         10  -1
  liqOrb                    -0.089     -0.096  +0.007         10          6  +4
  liqSweepOb                -0.095     -0.097  +0.002         11          7  +4
  liquiditySweep            -0.099     -0.142  +0.043         12         15  -3
  valueGap                  -0.110     -0.120  +0.010         13         11  +2
  luxTrendBreakK2           -0.117     -0.130  +0.013         14         13  +1
  luxTrendBreak             -0.123     -0.146  +0.023         15         16  -1
  sweepReversalOte          -0.128     -0.265  +0.137         16         28  -12
  luxSweepWickF             -0.138     -0.193  +0.055         17         20  -3
  liqObRetest               -0.139     -0.158  +0.019         18         17  +1
  nifty50_ict               -0.143     -0.078  -0.065         19          3  +16
  luxSweepWick3             -0.147     -0.180  +0.033         20         18  +2
  srFib                     -0.152     -0.276  +0.124         21         30  -9
  luxSweepWick              -0.152     -0.194  +0.042         22         21  +1
  bollinger                 -0.153     -0.224  +0.071         23         24  -1
  srZoneFlow                -0.169     -0.278  +0.109         24         31  -7
  srFlowPlain               -0.171     -0.192  +0.021         25         19  +6
  srFlow                    -0.173     -0.200  +0.027         26         22  +4
  luxSweepBoth              -0.183     -0.229  +0.046         27         25  +2
  ai_vwap_momentum          -0.192     -0.245  +0.053         28         26  +2
  intraday_roc              -0.193     -0.255  +0.062         29         27  +2
  supertrend                -0.199     -0.274  +0.075         30         29  +1
  ai_bearish_momentum       -0.204     -0.217  +0.013         31         23  +8
  ema_rsi                   -0.250     -0.330  +0.080         32         33  -1
  aggShortCircuit           -0.315     -0.293  -0.022         33         32  +1
  nifty_trend               -0.412     -0.441  +0.029         34         34  same
  vwap_reversion               n/a        n/a   n/a          35         35  same

rank correlation (Spearman rho) : 0.856 over 35 rows
mean |rank move|               : 3.7 places
top-5 agreed by both tapes : 3 of 5 -> zarattini_momentum, trend_day_struct, ai_mean_reversion
DROPPED by the second tape     : trend_day, trend_day_adr
Those rows are IN the top 5 on one tape and OUT of it on the other, so their place is a
property of the sample, not of the strategy. Cutting the table to those five rows would be
selecting noise, which is the exact mistake the trend_day row was parked on.
