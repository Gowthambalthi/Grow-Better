import re

with open('src/scalping-app.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Update getNiftyLegs in history
content = re.sub(
    r"\{\s*legNumber:\s*\"Leg 1\",\s*type:\s*\"SELL_CALL\",\s*name:\s*`\$\{cStrk\} CE`,\s*strike:\s*cStrk,\s*entryPrem:\s*58\.4,\s*exitPrem:\s*12\.2,\s*pnl:\s*1155\.0,\s*status:\s*\"DECAYED \(WIN\)\",\s*chartUrl:\s*'[^']+'\s*\}",
    r"{ legNumber: \"Leg 1\", type: \"SELL_CALL\", name: `${cStrk} CE`, strike: cStrk, entryPrem: 58.4, exitPrem: 12.2, pnl: 1155.0, status: \"DECAYED (WIN)\", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY261123C${cStrk}` }",
    content
)
content = re.sub(
    r"\{\s*legNumber:\s*\"Leg 2\",\s*type:\s*\"SELL_PUT\",\s*name:\s*`\$\{pStrk\} PE`,\s*strike:\s*pStrk,\s*entryPrem:\s*68\.0,\s*exitPrem:\s*isLoss \? 85\.0 : 14\.0,\s*pnl:\s*isLoss \? -425\.0 : 1350\.0,\s*slHit:\s*isLoss,\s*status:\s*isLoss \? \"SL HIT \(\+25%\)\" : \"DECAYED \(WIN\)\",\s*chartUrl:\s*'[^']+'\s*\}",
    r"{ legNumber: \"Leg 2\", type: \"SELL_PUT\", name: `${pStrk} PE`, strike: pStrk, entryPrem: 68.0, exitPrem: isLoss ? 85.0 : 14.0, pnl: isLoss ? -425.0 : 1350.0, slHit: isLoss, status: isLoss ? \"SL HIT (+25%)\" : \"DECAYED (WIN)\", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY261123P${pStrk}` }",
    content
)
content = re.sub(
    r"\{\s*legNumber:\s*\"Leg 3 \(Hedge\)\",\s*type:\s*\"BUY_CALL_HEDGE\",\s*name:\s*`\$\{cStrk \+ 350\} CE`,\s*strike:\s*cStrk \+ 350,\s*entryPrem:\s*21\.0,\s*exitPrem:\s*3\.8,\s*pnl:\s*-430\.0,\s*status:\s*\"HEDGE DRAG\",\s*chartUrl:\s*'[^']+'\s*\}",
    r"{ legNumber: \"Leg 3 (Hedge)\", type: \"BUY_CALL_HEDGE\", name: `${cStrk + 350} CE`, strike: cStrk + 350, entryPrem: 21.0, exitPrem: 3.8, pnl: -430.0, status: \"HEDGE DRAG\", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY261123C${cStrk + 350}` }",
    content
)
content = re.sub(
    r"\{\s*legNumber:\s*\"Leg 4 \(Hedge\)\",\s*type:\s*\"BUY_PUT_HEDGE\",\s*name:\s*`\$\{pStrk - 350\} PE`,\s*strike:\s*pStrk - 350,\s*entryPrem:\s*26\.5,\s*exitPrem:\s*isLoss \? 32\.0 : 6\.0,\s*pnl:\s*isLoss \? 137\.5 : -400\.0,\s*status:\s*isLoss \? \"HEDGE GAIN\" : \"HEDGE DRAG\",\s*chartUrl:\s*'[^']+'\s*\}",
    r"{ legNumber: \"Leg 4 (Hedge)\", type: \"BUY_PUT_HEDGE\", name: `${pStrk - 350} PE`, strike: pStrk - 350, entryPrem: 26.5, exitPrem: isLoss ? 32.0 : 6.0, pnl: isLoss ? 137.5 : -400.0, status: isLoss ? \"HEDGE GAIN\" : \"HEDGE DRAG\", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY261123P${pStrk - 350}` }",
    content
)

# 2. Update getBankNiftyLegs in history
content = re.sub(
    r"\{\s*legNumber:\s*\"Leg 1\",\s*type:\s*\"SELL_CALL\",\s*name:\s*`\$\{cStrk\} CE`,\s*strike:\s*cStrk,\s*entryPrem:\s*220\.0,\s*exitPrem:\s*52\.0,\s*pnl:\s*2520\.0,\s*status:\s*\"DECAYED \(WIN\)\",\s*chartUrl:\s*'[^']+'\s*\}",
    r"{ legNumber: \"Leg 1\", type: \"SELL_CALL\", name: `${cStrk} CE`, strike: cStrk, entryPrem: 220.0, exitPrem: 52.0, pnl: 2520.0, status: \"DECAYED (WIN)\", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY261123C${cStrk}` }",
    content
)
content = re.sub(
    r"\{\s*legNumber:\s*\"Leg 2\",\s*type:\s*\"SELL_PUT\",\s*name:\s*`\$\{pStrk\} PE`,\s*strike:\s*pStrk,\s*entryPrem:\s*232\.0,\s*exitPrem:\s*isLoss \? 290\.0 : 48\.0,\s*pnl:\s*isLoss \? -870\.0 : 2760\.0,\s*slHit:\s*isLoss,\s*status:\s*isLoss \? \"SL HIT \(\+25%\)\" : \"DECAYED \(WIN\)\",\s*chartUrl:\s*'[^']+'\s*\}",
    r"{ legNumber: \"Leg 2\", type: \"SELL_PUT\", name: `${pStrk} PE`, strike: pStrk, entryPrem: 232.0, exitPrem: isLoss ? 290.0 : 48.0, pnl: isLoss ? -870.0 : 2760.0, slHit: isLoss, status: isLoss ? \"SL HIT (+25%)\" : \"DECAYED (WIN)\", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY261123P${pStrk}` }",
    content
)
content = re.sub(
    r"\{\s*legNumber:\s*\"Leg 3 \(Hedge\)\",\s*type:\s*\"BUY_CALL_HEDGE\",\s*name:\s*`\$\{cStrk \+ 900\} CE`,\s*strike:\s*cStrk \+ 900,\s*entryPrem:\s*68\.0,\s*exitPrem:\s*11\.5,\s*pnl:\s*-847\.5,\s*status:\s*\"HEDGE DRAG\",\s*chartUrl:\s*'[^']+'\s*\}",
    r"{ legNumber: \"Leg 3 (Hedge)\", type: \"BUY_CALL_HEDGE\", name: `${cStrk + 900} CE`, strike: cStrk + 900, entryPrem: 68.0, exitPrem: 11.5, pnl: -847.5, status: \"HEDGE DRAG\", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY261123C${cStrk + 900}` }",
    content
)
content = re.sub(
    r"\{\s*legNumber:\s*\"Leg 4 \(Hedge\)\",\s*type:\s*\"BUY_PUT_HEDGE\",\s*name:\s*`\$\{pStrk - 1000\} PE`,\s*strike:\s*pStrk - 1000,\s*entryPrem:\s*74\.0,\s*exitPrem:\s*isLoss \? 95\.0 : 14\.0,\s*pnl:\s*isLoss \? 315\.0 : -900\.0,\s*status:\s*isLoss \? \"HEDGE GAIN\" : \"HEDGE DRAG\",\s*chartUrl:\s*'[^']+'\s*\}",
    r"{ legNumber: \"Leg 4 (Hedge)\", type: \"BUY_PUT_HEDGE\", name: `${pStrk - 1000} PE`, strike: pStrk - 1000, entryPrem: 74.0, exitPrem: isLoss ? 95.0 : 14.0, pnl: isLoss ? 315.0 : -900.0, status: isLoss ? \"HEDGE GAIN\" : \"HEDGE DRAG\", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY261123P${pStrk - 1000}` }",
    content
)

# 3. Update renderLegRow to point to exact option leg contract
old_render_leg_chart = """                    const isGain = pnlVal >= 0;
                    const legChartUrl = (symCode === 'BANKNIFTY' || String(leg.name || '').includes('6') || String(leg.chartUrl || '').includes('BANKNIFTY')) ? 'https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY&interval=5' : 'https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY&interval=5';"""

new_render_leg_chart = """                    const isGain = pnlVal >= 0;
                    const isBnf = (symCode === 'BANKNIFTY' || String(leg.name || '').includes('6') || String(leg.chartUrl || '').includes('BANKNIFTY'));
                    const symClean = isBnf ? 'BANKNIFTY' : 'NIFTY';
                    const strikeNum = parseInt(String(leg.strike || leg.name || '').replace(/\\D/g, '')) || (isBnf ? 62600 : 25600);
                    const tvOptSym = `NSE:${symClean}261123${isCall ? 'C' : 'P'}${strikeNum}`;
                    const legChartUrl = (leg.chartUrl && leg.chartUrl.includes('261123'))
                      ? leg.chartUrl
                      : `https://in.tradingview.com/chart/?symbol=${encodeURIComponent(tvOptSym)}`;"""

if old_render_leg_chart in content:
    content = content.replace(old_render_leg_chart, new_render_leg_chart)
    print("Replaced legChartUrl in renderLegRow!")
else:
    print("Warning: old_render_leg_chart not matched directly")

# 4. Update live Strangle leg cards
old_live_chart_block = """              const symClean = String(c.symbol).toUpperCase().replace(/[^A-Z]/g, '');
              const chartUrl = (symClean === 'BANKNIFTY' || symClean.includes('BANK'))
                ? 'https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY&interval=5'
                : 'https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY&interval=5';"""

new_live_chart_block = """              const symClean = String(c.symbol).toUpperCase().replace(/[^A-Z]/g, '');
              const strikeClean = parseInt(String(leg.strike || leg.name || '').replace(/\\D/g, '')) || (symClean.includes('BANK') ? 63000 : 25600);
              const tvOptSym = `NSE:${symClean}261123${typeChar}${strikeClean}`;
              const chartUrl = `https://in.tradingview.com/chart/?symbol=${encodeURIComponent(tvOptSym)}`;"""

if old_live_chart_block in content:
    content = content.replace(old_live_chart_block, new_live_chart_block)
    print("Replaced live chart URL in strangle cards to exact option leg!")
else:
    print("Warning: old_live_chart_block not matched directly")

with open('src/scalping-app.jsx', 'w', encoding='utf-8') as f:
    f.write(content)

print("Finished patching src/scalping-app.jsx!")
