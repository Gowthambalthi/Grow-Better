import json

history_file = 'data/options/strangle_history.json'
with open(history_file, 'r', encoding='utf-8') as f:
    sessions = json.load(f)

for s in sessions:
    # Update nifty legs
    for leg in s.get('niftyLegs', []):
        leg['chartUrl'] = 'https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY&interval=5'
    # Update bank nifty legs
    for leg in s.get('bankNiftyLegs', []):
        leg['chartUrl'] = 'https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY&interval=5'

with open(history_file, 'w', encoding='utf-8') as f:
    json.dump(sessions, f, indent=2)

print(f"Updated all {len(sessions)} sessions in {history_file} with valid TradingView Index charts!")
