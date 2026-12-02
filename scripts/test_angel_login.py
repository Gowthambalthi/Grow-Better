import os
import requests
import pyotp
import json
import time

def test_angel():
    api_key = os.getenv("ANGEL_API_KEY", "oSWfzMeN")
    client_code = os.getenv("ANGEL_CLIENT_CODE", "AACA154788")
    password = os.getenv("ANGEL_PASSWORD", "0671")
    totp_secret = os.getenv("ANGEL_TOTP_SECRET", "BQTTOLITAFLL7LLPVMKXRZ7YIE")
    base_url = os.getenv("ANGEL_BASE_URL", "https://apiconnect.angelone.in")

    totp = pyotp.TOTP(totp_secret).now()
    print(f"Generated TOTP for {client_code}: {totp}")

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-UserType": "USER",
        "X-SourceID": "WEB",
        "X-ClientLocalIP": "127.0.0.1",
        "X-ClientPublicIP": "127.0.0.1",
        "X-MACAddress": "00:00:00:00:00:00",
        "X-PrivateKey": api_key,
    }

    login_url = f"{base_url}/rest/auth/angelbroking/user/v1/loginByPassword"
    payload = {
        "clientcode": client_code,
        "password": password,
        "totp": totp
    }

    print(f"Connecting to Angel One: {login_url}...")
    try:
        r = requests.post(login_url, json=payload, headers=headers, timeout=10)
        print("Response status:", r.status_code)
        res = r.json()
        print("Response json:", res)
        if res.get("status") is True:
            data = res.get("data", {})
            print("LOGIN SUCCESS!")
            print("jwtToken snippet:", data.get("jwtToken")[:30], "...")
            print("feedToken snippet:", data.get("feedToken")[:30], "...")
            
            # Save session
            session_data = {
                "session": {
                    "jwtToken": data.get("jwtToken"),
                    "refreshToken": data.get("refreshToken"),
                    "feedToken": data.get("feedToken"),
                    "apiKey": api_key,
                    "clientCode": client_code
                },
                "sessionAt": int(time.time() * 1000)
            }
            with open("data/.angel_session.json", "w", encoding="utf-8") as f:
                json.dump(session_data, f, indent=2)
            print("Saved to data/.angel_session.json")
            return session_data["session"]
        else:
            print("Login failed message:", res.get("message"))
            # Try reading cached session
            if os.path.exists("data/.angel_session.json"):
                with open("data/.angel_session.json", "r", encoding="utf-8") as f:
                    cached = json.load(f)
                    print("Found cached session from data/.angel_session.json")
                    return cached.get("session")
    except Exception as e:
        print("Error connecting:", e)
        if os.path.exists("data/.angel_session.json"):
            with open("data/.angel_session.json", "r", encoding="utf-8") as f:
                cached = json.load(f)
                return cached.get("session")

if __name__ == "__main__":
    test_angel()
