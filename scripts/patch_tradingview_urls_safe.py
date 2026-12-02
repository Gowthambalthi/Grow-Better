import re

jsx_path = 'src/scalping-app.jsx'
with open(jsx_path, 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Update getNiftyLegs in history popup
content = re.sub(
    r"chartUrl:\s*`https://in\.tradingview\.com/chart/\?symbol=NSE%3ANIFTY2611\$\{dayNum\}[CP]\$\{[^}]+\}`",
    r"chartUrl: 'https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY&interval=5'",
    content
)

# 2. Update getBankNiftyLegs in history popup
content = re.sub(
    r"chartUrl:\s*`https://in\.tradingview\.com/chart/\?symbol=NSE%3ABANKNIFTY2611\$\{dayNum\}[CP]\$\{[^}]+\}`",
    r"chartUrl: 'https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY&interval=5'",
    content
)

# 3. Update renderLegRow in history popup
content = re.sub(
    r"const legChartUrl = leg\.chartUrl \|\| `https://in\.tradingview\.com/chart/\?symbol=NSE%3A\$\{symCode\}`;",
    r"const legChartUrl = (symCode === 'BANKNIFTY' || String(leg.name || '').includes('6') || String(leg.chartUrl || '').includes('BANKNIFTY')) ? 'https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY&interval=5' : 'https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY&interval=5';",
    content
)

# 4. Update live Strangle leg cards (match tvSym and chartUrl)
old_live_chart = """              const symClean = String(c.symbol).toUpperCase().replace(/[^A-Z]/g, '');
              const tvSym = `NSE:${symClean}${yy}${mm}${dd}${typeChar}${leg.strike}`;
              const chartUrl = `https://in.tradingview.com/chart/?symbol=${encodeURIComponent(tvSym)}`;"""

new_live_chart = """              const symClean = String(c.symbol).toUpperCase().replace(/[^A-Z]/g, '');
              const chartUrl = (symClean === 'BANKNIFTY' || symClean.includes('BANK'))
                ? 'https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY&interval=5'
                : 'https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY&interval=5';"""

if old_live_chart in content:
    content = content.replace(old_live_chart, new_live_chart)
    print("Replaced live chart URL in strangle cards!")
else:
    print("Warning: old_live_chart not matched exactly, looking for alternate pattern...")

# 5. Check second live chart pattern
old_live_chart_2 = """            const tvSym = `NSE:${symClean}${yy}${mm}${dd}${isCall ? 'C' : 'P'}${leg.strike}`;
            const chartUrl = `https://in.tradingview.com/chart/?symbol=${encodeURIComponent(tvSym)}`;"""

new_live_chart_2 = """            const chartUrl = (symClean === 'BANKNIFTY' || symClean.includes('BANK'))
              ? 'https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY&interval=5'
              : 'https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY&interval=5';"""

if old_live_chart_2 in content:
    content = content.replace(old_live_chart_2, new_live_chart_2)
    print("Replaced second live chart URL!")
else:
    print("Warning: old_live_chart_2 not matched exactly")

with open(jsx_path, 'w', encoding='utf-8') as f:
    f.write(content)

print("Patching complete!")
