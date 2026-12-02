import json
import requests

with open('data/.angel_session.json') as f:
    sess = json.load(f)['session']

headers = {
    'Authorization': f"Bearer {sess['jwtToken']}",
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    'X-UserType': 'USER',
    'X-SourceID': 'WEB',
    'X-ClientLocalIP': '127.0.0.1',
    'X-ClientPublicIP': '127.0.0.1',
    'X-MACAddress': '00:00:00:00:00:00',
    'X-PrivateKey': sess['apiKey'],
}

tokens = ['2049', '760073', '3736', '5449', '3466', '759251']
r = requests.post('https://apiconnect.angelone.in/rest/secure/angelbroking/market/v1/quote/', json={'mode': 'FULL', 'exchangeTokens': {'NSE': tokens}}, headers=headers, timeout=10)
print('Status:', r.status_code)
data = r.json()
print("Success:", data.get("status"))
for q in data.get('data', {}).get('fetched', []):
    ltp = q.get('ltp')
    close = q.get('close')
    chg = ltp - close if (ltp is not None and close is not None) else 0
    pct = (chg / close * 100) if close else 0
    print(f"{q.get('tradingSymbol')}: LTP={ltp}, Close={close}, Chg={chg:.2f}, Pct={pct:.2f}%")
