with open('scripts/track_live_strangle_pnl.py', 'r', encoding='utf-8') as f:
    text = f.read()

text = text.replace(
    '"chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE:{sym_name}{yy}{mm}{dd}C{call_leg.get(\'strike\')}"',
    '"chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%{tv_code}&interval=5"'
)
text = text.replace(
    '"chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE:{sym_name}{yy}{mm}{dd}P{put_leg.get(\'strike\')}"',
    '"chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%{tv_code}&interval=5"'
)
text = text.replace(
    '"chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE:{sym_name}{yy}{mm}{dd}C{c_hdg.get(\'strike\')}"',
    '"chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%{tv_code}&interval=5"'
)
text = text.replace(
    '"chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE:{sym_name}{yy}{mm}{dd}P{p_hdg.get(\'strike\')}"',
    '"chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%{tv_code}&interval=5"'
)
text = text.replace(
    "sym_name = 'BANKNIFTY' if 'BANK' in sym_key.upper() else 'NIFTY'",
    "sym_name = 'BANKNIFTY' if 'BANK' in sym_key.upper() else 'NIFTY'\n        tv_code = ':BANKNIFTY' if sym_name == 'BANKNIFTY' else ':NIFTY'"
)

with open('scripts/track_live_strangle_pnl.py', 'w', encoding='utf-8') as f:
    f.write(text)

print('Updated track_live_strangle_pnl.py successfully!')
