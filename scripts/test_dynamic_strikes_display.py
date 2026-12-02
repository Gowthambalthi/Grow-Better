import sys
sys.path.insert(0, 'scripts')
import options_helper as oh

days = [
    ('2026-11-11', 25420.0, 60583.85),
    ('2026-11-12', 25308.1, 60801.85),
    ('2026-11-13', 25225.0, 61300.55),
    ('2026-11-16', 25275.0, 61394.25),
    ('2026-11-17', 25379.0, 61816.70),
    ('2026-11-18', 25323.15, 62204.10),
]

print(f"{'Date':<12} {'NF Spot':>8} {'NF Sell Strikes':>20} {'NF Hedges':>20} | {'BN Spot':>9} {'BN Sell Strikes':>22} {'BN Hedges':>22}")
print('-'*115)
for d, nf_sp, bn_sp in days:
    nf = oh.compute_dynamic_strikes('NIFTY', nf_sp)
    bn = oh.compute_dynamic_strikes('BANKNIFTY', bn_sp)
    nf_sell = f"{nf['callSellStrike']} CE / {nf['putSellStrike']} PE"
    nf_hdg  = f"{nf['callHedgeStrike']} CE / {nf['putHedgeStrike']} PE"
    bn_sell = f"{bn['callSellStrike']} CE / {bn['putSellStrike']} PE"
    bn_hdg  = f"{bn['callHedgeStrike']} CE / {bn['putHedgeStrike']} PE"
    print(f"{d:<12} {nf_sp:>8.1f} {nf_sell:>20} {nf_hdg:>20} | {bn_sp:>9.1f} {bn_sell:>22} {bn_hdg:>22}")
