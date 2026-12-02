with open('scripts/options_helper.py', 'r', encoding='utf-8') as f:
    text = f.read()

gift_code = """
def fetch_live_gift_nifty():
    \"\"\"Fetches live GIFT NIFTY (NSE IFSC) quote.\"\"\"
    import urllib.request, json
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        req = urllib.request.Request('https://groww.in/indices/global-indices/sgx-nifty', headers=headers)
        html = urllib.request.urlopen(req, timeout=6).read().decode('utf-8')
        idx = html.find('__NEXT_DATA__')
        if idx != -1:
            s = html[idx:]
            s1 = s.find('>')
            s2 = s.find('</script>')
            d = json.loads(s[s1+1:s2])
            pd = d.get('props', {}).get('pageProps', {}).get('globalIndicesData', {}).get('priceData', {})
            val = float(pd.get('value') or 0.0)
            if val > 10000:
                chg = float(pd.get('dayChange') or 0.0)
                pct = float(pd.get('dayChangePerc') or 0.0)
                cls = float(pd.get('close') or (val - chg))
                return {
                    'symbol': 'GIFT NIFTY',
                    'price': val,
                    'change': chg,
                    'changePct': pct,
                    'close': cls,
                    'status': 'LIVE'
                }
    except Exception as e:
        pass
    return None
"""

if 'def fetch_live_gift_nifty' not in text:
    text += gift_code
    with open('scripts/options_helper.py', 'w', encoding='utf-8') as f:
        f.write(text)
    print('Added fetch_live_gift_nifty to scripts/options_helper.py')
else:
    print('fetch_live_gift_nifty already present')
