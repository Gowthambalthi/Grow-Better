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

r = requests.get("https://apiconnect.angelone.in/rest/secure/angelbroking/user/v1/getProfile", headers=headers, timeout=10)
print("Profile status:", r.status_code)
print("Profile res:", r.json())
