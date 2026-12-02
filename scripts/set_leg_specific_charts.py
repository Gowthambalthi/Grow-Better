import json, re

with open('data/options/strangle_history.json', 'r', encoding='utf-8') as f:
    sessions = json.load(f)

for s in sessions:
    # NIFTY LEGS
    for leg in s.get('niftyLegs', []):
        is_call = 'CALL' in leg.get('type', '') or 'CE' in leg.get('name', '')
        type_char = 'C' if is_call else 'P'
        strike = leg.get('strike') or int(re.sub(r'\D', '', leg.get('name', '25600')))
        leg['chartUrl'] = f"https://in.tradingview.com/chart/?symbol=NSE:NIFTY261123{type_char}{strike}"

    # BANKNIFTY LEGS
    for leg in s.get('bankNiftyLegs', []):
        is_call = 'CALL' in leg.get('type', '') or 'CE' in leg.get('name', '')
        type_char = 'C' if is_call else 'P'
        strike = leg.get('strike') or int(re.sub(r'\D', '', leg.get('name', '62600')))
        leg['chartUrl'] = f"https://in.tradingview.com/chart/?symbol=NSE:BANKNIFTY261123{type_char}{strike}"

with open('data/options/strangle_history.json', 'w', encoding='utf-8') as f:
    json.dump(sessions, f, indent=2)

print("Updated data/options/strangle_history.json with exact option leg contract URLs!")
