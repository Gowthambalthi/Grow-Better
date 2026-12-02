import os
import requests
import json

def test_angel_data():
    with open("data/.angel_session.json", "r", encoding="utf-8") as f:
        sess = json.load(f)["session"]

    jwt_token = sess["jwtToken"]
    api_key = sess["apiKey"]
    client_code = sess["clientCode"]
    feed_token = sess["feedToken"]
    base_url = "https://apiconnect.angelone.in"

    headers = {
        "Authorization": f"Bearer {jwt_token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-UserType": "USER",
        "X-SourceID": "WEB",
        "X-ClientLocalIP": "127.0.0.1",
        "X-ClientPublicIP": "127.0.0.1",
        "X-MACAddress": "00:00:00:00:00:00",
        "X-PrivateKey": api_key,
        "x-api-key": api_key,
        "x-client-code": client_code,
        "x-feed-token": feed_token,
    }

    # 1. Test RMS Funds
    print("Fetching Angel One RMS Funds...")
    r_rms = requests.get(f"{base_url}/rest/secure/angelbroking/user/v1/getRMS", headers=headers, timeout=10)
    print("RMS Status:", r_rms.status_code)
    print("RMS Data:", r_rms.json())

    # 2. Test Live Quotes (RELIANCE: token 2885, TCS: token 11536, INFY: token 1594, HDFCBANK: token 1333)
    quote_payload = {
        "mode": "FULL",
        "exchangeTokens": {
            "NSE": ["2885", "11536", "1594", "1333"]
        }
    }
    print("\nFetching Live Quotes from Angel One...")
    r_quote = requests.post(f"{base_url}/rest/secure/angelbroking/market/v1/quote/", json=quote_payload, headers=headers, timeout=10)
    print("Quote Status:", r_quote.status_code)
    quote_res = r_quote.json()
    print("Quote Res Status:", quote_res.get("status"))
    fetched = quote_res.get("data", {}).get("fetched", [])
    print(f"Fetched {len(fetched)} live quotes:")
    for q in fetched:
        print(f"  {q.get('tradingSymbol')}: LTP ₹{q.get('ltp')} Open: ₹{q.get('open')} High: ₹{q.get('high')} Low: ₹{q.get('low')} Close: ₹{q.get('close')} Volume: {q.get('tradeVolume')}")

if __name__ == "__main__":
    test_angel_data()
