import urllib.request
import json
import time

time.sleep(2)
req = urllib.request.Request('http://127.0.0.1:4000/api/chart/RELIANCE?tf=5m', headers={'Accept': 'application/json'})
with urllib.request.urlopen(req, timeout=15) as r:
    data = json.loads(r.read().decode())
    print('HTTP Status:', r.status)
    q = data.get('quote', {})
    print('Symbol:', data.get('symbol'))
    print('LTP:', q.get('ltp'), 'Chg:', q.get('change'), f"({q.get('changePct')}%)")
    print('OHLC:', f"O={q.get('open')}, H={q.get('high')}, L={q.get('low')}")
    print('Session CVD:', data.get('cvd'), 'Bar Delta:', data.get('delta'), 'Buyer%:', f"{data.get('buyerPct')}%")
    ai = data.get('aiPrediction', {})
    print('AI Prediction:', f"{ai.get('direction')} ({ai.get('probability')}%) -> Tgt: ₹{ai.get('target')}, SL: ₹{ai.get('stopLoss')}")
