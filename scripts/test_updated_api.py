import urllib.request
import json

def test_endpoint(url, desc):
    try:
        req = urllib.request.urlopen(f"http://localhost:4000{url}")
        data = json.loads(req.read().decode('utf-8'))
        print(f"PASS [200]: {desc} ({url})")
        return data
    except Exception as e:
        print(f"FAIL: {desc} ({url}) -> {e}")
        return None

print("=== VERIFYING ALL MARKET PULSE BACKEND ENDPOINTS ===")
# 1. Market Breadth
b = test_endpoint("/market/market-breadth", "Market Breadth")
if b and 'breadth' in b:
    br = b['breadth']
    print(f"  Breadth: advancing={br.get('advancing')}, declining={br.get('declining')}, adRatio={br.get('adRatio')}, advancingPercent={br.get('advancingPercent')}%, total={br.get('total')}")

# 2. Header Indices date
ind = test_endpoint("/market/indices", "Market Indices")
if ind:
    print(f"  lastUpdated: {ind.get('lastUpdated')}")

# 3. Momentum Leaders - Large Cap
m_large = test_endpoint("/market/momentum-leaders?limit=12&capFilter=large&timeframe=daily", "Momentum Leaders Large")
if m_large and 'leaders' in m_large:
    print(f"  Large leaders count: {len(m_large['leaders'])}")
    if m_large['leaders']:
        top = m_large['leaders'][0]
        print(f"  #1 Large: {top.get('symbol')} CMP: ₹{top.get('lastPrice')} PChg: {top.get('pChange')}% Score: {top.get('momentumScore')} 52W: ₹{top.get('yearHigh')} Setup: {top.get('setup')}")

# 4. Momentum Leaders - Mid Cap
m_mid = test_endpoint("/market/momentum-leaders?limit=12&capFilter=mid&timeframe=daily", "Momentum Leaders Midcap")
if m_mid and 'leaders' in m_mid:
    print(f"  Mid leaders count: {len(m_mid['leaders'])}")
    if m_mid['leaders']:
        top = m_mid['leaders'][0]
        print(f"  #1 Mid: {top.get('symbol')} CMP: ₹{top.get('lastPrice')} PChg: {top.get('pChange')}% Score: {top.get('momentumScore')} 52W: ₹{top.get('yearHigh')} Setup: {top.get('setup')}")

# 5. Momentum Leaders - Small Cap
m_sml = test_endpoint("/market/momentum-leaders?limit=12&capFilter=small&timeframe=weekly", "Momentum Leaders Smallcap")
if m_sml and 'leaders' in m_sml:
    print(f"  Small leaders count: {len(m_sml['leaders'])}")
    if m_sml['leaders']:
        top = m_sml['leaders'][0]
        print(f"  #1 Small: {top.get('symbol')} CMP: ₹{top.get('lastPrice')} PChg: {top.get('pChange')}% Score: {top.get('momentumScore')} 52W: ₹{top.get('yearHigh')} Setup: {top.get('setup')}")

# 6. Index Constituents Heatmap
hm = test_endpoint("/market/index-constituents?index=NIFTY%2050&period=m", "Heatmap Nifty 50 Month")
if hm and 'stocks' in hm:
    print(f"  Nifty 50 stocks count: {len(hm['stocks'])}")
    if hm['stocks']:
        s0 = hm['stocks'][0]
        print(f"  #1 Stock: {s0.get('symbol')} CMP: ₹{s0.get('lastPrice')} MktCap: ₹{s0.get('marketCap')}Cr 1M PChg: {s0.get('pChange')}%")

# 7. Smart Money FII/DII Trends
f_trends = test_endpoint("/smart-money/fii-dii/trends?days=10", "FII/DII Trends 10D")
if f_trends and 'trends' in f_trends:
    print(f"  Trends rows: {len(f_trends['trends'])}")
    if f_trends['trends']:
        t0 = f_trends['trends'][0]
        print(f"  Latest row: date={t0.get('date')} FII Net: ₹{t0.get('fii_net')}Cr DII Net: ₹{t0.get('dii_net')}Cr Total: ₹{t0.get('total')}Cr")

# 8. Smart Money FII/DII Pressure
f_press = test_endpoint("/smart-money/fii-dii/pressure?days=10", "FII/DII Pressure 10D")
if f_press and 'analysis' in f_press:
    a = f_press['analysis']
    print(f"  Pressure 10D: FII Total: ₹{a.get('fii_total_net')}Cr ({a.get('fii_sentiment')}) DII Total: ₹{a.get('dii_total_net')}Cr ({a.get('dii_sentiment')}) Combined: ₹{a.get('combined_net')}Cr ({a.get('overall_sentiment')})")

# 9. Smart Money FII/DII OI
f_oi = test_endpoint("/smart-money/fii-dii/oi?days=30", "FII/DII OI 30D")
if f_oi and 'data' in f_oi:
    print(f"  OI data points: {len(f_oi['data'])}")
    if f_oi['data']:
        o0 = f_oi['data'][-1]
        print(f"  Latest OI: date={o0.get('date')} FII: {o0.get('FII')} DII: {o0.get('DII')} Client: {o0.get('Client')} Pro: {o0.get('Pro')}")

# 10. Backtests
bt = test_endpoint("/backtests/market-pulse", "Market Pulse Backtests")
if bt and 'components' in bt:
    print(f"  Backtest components: {list(bt['components'].keys())}")
