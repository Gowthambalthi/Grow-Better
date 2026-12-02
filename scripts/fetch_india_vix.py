"""
scripts/fetch_india_vix.py
-------------------------
Fetches India VIX daily candles (NSE token 26017) and saves them locally.

India VIX is the market's own 30-day implied volatility quote. Without it there is no
way to test whether options are rich or cheap, which is the single input every honest
premium-selling study (and every GitHub repo worth reading) conditions on.

Output: data/institutional/india_vix_daily.json
Usage : python scripts/fetch_india_vix.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "institutional", "india_vix_daily.json")

NODE = r"""
const axios = require('axios');
const angelAuth = require('./angelone/auth');
const env = require('./config/env');

(async () => {
  try {
    const authRes = await angelAuth.login();
    const session = authRes.session;
    const apiKey = env.angel.apiKey();
    const headers = {
      'Authorization': 'Bearer ' + session.jwtToken,
      'Content-Type': 'application/json',
      'Accept': 'application/json',
      'X-UserType': 'USER',
      'X-SourceID': 'WEB',
      'X-ClientLocalIP': '127.0.0.1',
      'X-ClientPublicIP': '127.0.0.1',
      'X-MACAddress': 'fe80::1',
      'X-PrivateKey': apiKey
    };
    const res = await axios.post(
      'https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData',
      { exchange: 'NSE', symboltoken: '99926017', interval: 'ONE_DAY',
        fromdate: '2022-01-01 09:15', todate: '2026-11-19 15:30' },
      { headers, timeout: 25000 }
    );
    console.log(JSON.stringify(res.data && res.data.data ? res.data.data : []));
  } catch (e) {
    console.error('ERR ' + (e.response ? e.response.status : '') + ' ' + e.message);
    process.exit(1);
  }
})();
"""


def main() -> int:
    for attempt in range(3):
        proc = subprocess.run(["node", "-e", NODE], capture_output=True, text=True,
                              cwd=ROOT, timeout=90)
        if proc.returncode == 0 and proc.stdout.strip():
            rows = json.loads(proc.stdout.strip())
            if not rows:
                print("empty response")
                return 1
            out = [{"date": r[0][:10], "o": float(r[1]), "h": float(r[2]),
                    "l": float(r[3]), "c": float(r[4])} for r in rows]
            os.makedirs(os.path.dirname(OUT), exist_ok=True)
            with open(OUT, "w", encoding="utf-8") as f:
                json.dump({"symbol": "INDIA VIX", "token": "99926017", "rows": out}, f, indent=1)
            print(f"saved {len(out)} rows: {out[0]['date']} -> {out[-1]['date']}")
            print(f"latest close: {out[-1]['c']:.2f}")
            return 0
        print(f"attempt {attempt+1} failed: {(proc.stderr or '').strip()[:200]}")
        time.sleep(12)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
