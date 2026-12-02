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

for name, ep in [
    ("Holdings", "https://apiconnect.angelone.in/rest/secure/angelbroking/portfolio/v1/getAllHolding"),
    ("Positions", "https://apiconnect.angelone.in/rest/secure/angelbroking/order/v1/getPosition")
]:
    r = requests.get(ep, headers=headers, timeout=10)
    print(f"{name} status: {r.status_code}")
    print(f"{name} data: {r.json()}")
