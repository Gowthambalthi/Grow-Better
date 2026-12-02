import re

with open('src/scalping-app.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Update CatalystCard definition
decl_pattern = re.compile(
    r"const CatalystCard = React\.memo\(function CatalystCard\(\{\s*c,\s*onCopy,\s*isCopied\s*\}\) \{\s*const ltp = Number\(c\.ltp \|\| 0\);",
    re.DOTALL
)
decl_sub = """const CatalystCard = React.memo(function CatalystCard({
  c,
  liveQuote,
  onCopy,
  isCopied
}) {
  const ltp = Number((liveQuote && liveQuote.price) || c.ltp || 0);
  const liveChange = (liveQuote && liveQuote.change != null) ? Number(liveQuote.change) : (c.change != null ? Number(c.change) : null);
  const livePChange = (liveQuote && liveQuote.pChange != null) ? Number(liveQuote.pChange) : null;"""
content, count1 = decl_pattern.subn(lambda m: decl_sub, content, count=1)
print("Patch 1 (decl):", count1)

# 2. Update effMove and dayChgVal
eff_pattern = re.compile(
    r"let effMove = \(hasPostNewsMove && Math\.abs\(postNewsMove\) >= 0\.01\) \? postNewsMove : movePct;\s*let dayChgVal = c\.change != null \? Number\(c\.change\) : \(c\.dayChange != null \? Number\(c\.dayChange\) : null\);",
    re.DOTALL
)
eff_sub = """let effMove = livePChange != null ? livePChange : ((hasPostNewsMove && Math.abs(postNewsMove) >= 0.01) ? postNewsMove : movePct);
        let dayChgVal = liveChange != null ? liveChange : (c.change != null ? Number(c.change) : (c.dayChange != null ? Number(c.dayChange) : null));"""
content, count2 = eff_pattern.subn(lambda m: eff_sub, content, count=1)
print("Patch 2 (effMove):", count2)

# 3. Update Action Row in CatalystCard
row_pattern = re.compile(
    r"\(\(\) => \{\s*const isRoutineBtn = /watch\|routine\|untradeable/i\.test\(finalBtnClass\) \|\| /routine\|watch/i\.test\(finalBtnLabel\) \|\| c\.tradeStatus === 'ROUTINE_DISCLOSURE';\s*if \(isRoutineBtn\) return null;",
    re.DOTALL
)
row_sub = """(() => {
    // Only suppress pure administrative spam notices (TDS, newspaper notices)
    const isStrictAdministrativeSpam = (c.tradeStatus === 'ROUTINE_DISCLOSURE' || /routine/i.test(finalBtnLabel)) && /newspaper|tds\\b|form\\s*15|concall\\s*transcript|loss\\s*of\\s*share|regulation\\s*47/i.test(String(c.title || '') + ' ' + String(c.description || ''));
    if (isStrictAdministrativeSpam) return null;"""
content, count3 = row_pattern.subn(lambda m: row_sub, content, count=1)
print("Patch 3 (action row):", count3)

# 4. Fallback explicitPct
prob_pattern = re.compile(
    r"const explicitPct = getCatalystProbability\(c\);",
    re.DOTALL
)
prob_sub = """let explicitPct = getCatalystProbability(c);
    if (!explicitPct || explicitPct === 0) {
      if (isSellAction) explicitPct = 80;
      else if (isBlowoutBeat || isBull || takeTrade || /order|bags?|contract|profit|beat|upgrade|joint\\s*venture|\\bjv\\b/i.test(String(c.title || ''))) explicitPct = 85;
      else explicitPct = 78;
    }"""
content, count4 = prob_pattern.subn(lambda m: prob_sub, content, count=1)
print("Patch 4 (probability fallback):", count4)

# 5. Update SSE event listeners
sse_pattern = re.compile(
    r"es\.addEventListener\('stock-tick', \(e\) => \{\s*try \{\s*const stock = JSON\.parse\(e\.data\);\s*if \(stock && stock\.symbol\) \{\s*const symUpper = stock\.symbol\.toUpperCase\(\);\s*setCatalysts\(prev => prev\.map\(c => \{\s*if \(c\.symbol && c\.symbol\.toUpperCase\(\) === symUpper\) \{\s*return \{\s*\.\.\.c,\s*ltp: stock\.ltp,\s*movePct: stock\.changePct != null \? stock\.changePct : c\.movePct,\s*postNewsMovePct: stock\.changePct != null \? stock\.changePct : c\.postNewsMovePct\s*\};\s*\}\s*return c;\s*\}\)\);\s*\}\s*\} catch \(_\) \{\}\s*\}\);",
    re.DOTALL
)
sse_sub = """es.addEventListener('stock-tick', (e) => {
          try {
            const stock = JSON.parse(e.data);
            if (stock && stock.symbol) {
              const symUpper = stock.symbol.toUpperCase();
              setBoardData(prev => {
                const prevQuotes = prev.quotes || {};
                const prevTop5 = Array.isArray(prev.top5Catalysts) ? prev.top5Catalysts : [];
                return {
                  ...prev,
                  quotes: {
                    ...prevQuotes,
                    [symUpper]: {
                      price: stock.ltp,
                      change: stock.change,
                      pChange: stock.changePct,
                      volume: stock.volume,
                      source: 'angel_ws2',
                      lastUpdated: new Date().toISOString()
                    }
                  },
                  top5Catalysts: prevTop5.map(c => {
                    if (c && c.symbol && c.symbol.toUpperCase() === symUpper) {
                      const entry = Number(c.priceAtFiling || c.entryPrice || c.basePrice || c.price || stock.ltp);
                      const pts = +(stock.ltp - entry).toFixed(2);
                      const pct = entry > 0 ? +((pts / entry) * 100).toFixed(2) : stock.changePct;
                      return {
                        ...c,
                        ltp: stock.ltp,
                        price: stock.ltp,
                        change: stock.change,
                        dayMovePct: stock.changePct != null ? stock.changePct : c.dayMovePct,
                        changePct: stock.changePct != null ? stock.changePct : c.changePct,
                        postNewsMovePts: pts,
                        postNewsMovePct: pct
                      };
                    }
                    return c;
                  })
                };
              });
              setCatalysts(prev => prev.map(c => {
                if (c.symbol && c.symbol.toUpperCase() === symUpper) {
                  return {
                    ...c,
                    ltp: stock.ltp,
                    price: stock.ltp,
                    change: stock.change,
                    movePct: stock.changePct != null ? stock.changePct : c.movePct,
                    dayMovePct: stock.changePct != null ? stock.changePct : c.dayMovePct,
                    postNewsMovePct: stock.changePct != null ? stock.changePct : c.postNewsMovePct
                  };
                }
                return c;
              }));
            }
          } catch (_) {}
        });

        es.addEventListener('catalysts-update', (e) => {
          try {
            const data = JSON.parse(e.data);
            if (data && Array.isArray(data.catalysts) && data.catalysts.length > 0) {
              setBoardData(prev => ({
                ...prev,
                top5Catalysts: data.catalysts
              }));
            }
          } catch (_) {}
        });

        es.addEventListener('news-tick', (e) => {
          try {
            const data = JSON.parse(e.data);
            if (data && Array.isArray(data.items) && data.items.length > 0) {
              setCatalysts(prev => {
                const existingIds = new Set(prev.map(p => p.id || p.title));
                const newItems = data.items.filter(item => !existingIds.has(item.id || item.title));
                return [...newItems, ...prev];
              });
              setAllFilings(prev => {
                const existingIds = new Set(prev.map(p => p.id || p.title));
                const newItems = data.items.filter(item => !existingIds.has(item.id || item.title));
                return [...newItems, ...prev];
              });
            }
          } catch (_) {}
        });"""
content, count5 = sse_pattern.subn(lambda m: sse_sub, content, count=1)
print("Patch 5 (SSE listeners):", count5)

# 6. Pass liveQuote to CatalystCard in top5DisplayList.map
render_pattern = re.compile(
    r"top5DisplayList\.map\(c => /\*#__PURE__\*/React\.createElement\(CatalystCard, \{\s*key: c\.symbol,\s*c: c,\s*onCopy: triggerCopy,\s*isCopied: copiedSymbol === c\.symbol\s*\}\)\)",
    re.DOTALL
)
render_sub = """top5DisplayList.map(c => /*#__PURE__*/React.createElement(CatalystCard, {
    key: c.symbol,
    c: c,
    liveQuote: boardData.quotes ? (boardData.quotes[c.symbol] || boardData.quotes[c.symbol && c.symbol.toUpperCase()]) : null,
    onCopy: triggerCopy,
    isCopied: copiedSymbol === c.symbol
  }))"""
content, count6 = render_pattern.subn(lambda m: render_sub, content, count=1)
print("Patch 6 (render pass liveQuote):", count6)

with open('src/scalping-app.jsx', 'w', encoding='utf-8') as f:
    f.write(content)

print("ALL PATCHES APPLIED.")
