# scripts/patch_both_day_and_after_news.py
import re

with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Update TopNewsSquareBox item pills: Both Day % and After News %
pattern_top_news = r'(\/\*#__PURE__\*\/React\.createElement\("span",\s*\{\s*className:\s*"top-news-price"[^}]+`₹\$\{ltp\.toFixed\(2\)\}`\),)[\s\S]+?(\/\*#__PURE__\*\/React\.createElement\("span",\s*\{\s*className:\s*`top-news-trade-pill \$\{pillClass\}`)'

replacement_top_news = r'''\1
    /*#__PURE__*/React.createElement("span", {
      style: {
        fontSize: '11px',
        fontWeight: 800,
        color: movePct > 0 ? '#16a34a' : movePct < 0 ? '#dc2626' : '#64748b',
        background: movePct > 0 ? 'rgba(22, 163, 74, 0.12)' : movePct < 0 ? 'rgba(220, 38, 38, 0.12)' : 'rgba(100, 116, 139, 0.12)',
        padding: '1px 5px',
        borderRadius: '4px',
        fontVariantNumeric: 'tabular-nums',
        whiteSpace: 'nowrap'
      },
      title: `Full Day session move from 09:15 open: ${signPct}${movePct.toFixed(2)}%`
    }, `${signPct}${movePct.toFixed(1)}% Day`),
    /*#__PURE__*/React.createElement("span", {
      style: {
        fontSize: '11px',
        fontWeight: 800,
        color: postNewsMove > 0 ? '#16a34a' : postNewsMove < 0 ? '#dc2626' : '#64748b',
        background: postNewsMove > 0 ? 'rgba(22, 163, 74, 0.15)' : postNewsMove < 0 ? 'rgba(220, 38, 38, 0.15)' : 'rgba(100, 116, 139, 0.12)',
        border: `1px solid ${postNewsMove > 0 ? 'rgba(22, 163, 74, 0.35)' : postNewsMove < 0 ? 'rgba(220, 38, 38, 0.35)' : 'rgba(100, 116, 139, 0.25)'}`,
        padding: '1px 5px',
        borderRadius: '4px',
        fontVariantNumeric: 'tabular-nums',
        whiteSpace: 'nowrap'
      },
      title: `After-News Move: ${postSign}${postNewsMove.toFixed(2)}% after announcement (Filing Price: ₹${Number(c.priceAtFiling || ltp || 0).toFixed(2)} → Live: ₹${ltp.toFixed(2)})`
    }, `${postSign}${postNewsMove.toFixed(1)}% After News`), \2'''

text, n1 = re.subn(pattern_top_news, replacement_top_news, text, count=1)
print(f'Match 1 (top news day + after news): {n1}')

# 2. Update CatalystCard pct wrap to show BOTH Day % and After News %
pattern_card_pct = r'(\/\*#__PURE__\*\/React\.createElement\("div",\s*\{\s*className:\s*"cat-pct-wrap"[^}]+style:\s*\{[^}]+\}\s*\},)[\s\S]+?(\/\*#__PURE__\*\/React\.createElement\("div",\s*\{\s*style:\s*\{\s*fontSize:\s*\'10\.5px\')'

replacement_card_pct = r'''\1
    /*#__PURE__*/React.createElement("div", {
      style: { display: 'flex', alignItems: 'center', gap: '5px', flexWrap: 'wrap' }
    },
      /*#__PURE__*/React.createElement("span", {
        className: `cat-pct-badge ${pctClass}`,
        title: `Full Day session move: ${signPct}${movePct.toFixed(2)}%`
      }, `${signPct}${movePct.toFixed(1)}% Day`),
      /*#__PURE__*/React.createElement("span", {
        className: `cat-pct-badge ${postClass}`,
        style: {
          border: `1px solid ${postNewsMove > 0 ? 'rgba(22, 163, 74, 0.35)' : postNewsMove < 0 ? 'rgba(220, 38, 38, 0.35)' : 'rgba(100, 116, 139, 0.25)'}`
        },
        title: `After-News Move: ${postSign}${postNewsMove.toFixed(2)}% after announcement (Filing Price: ₹${Number(c.priceAtFiling || ltp || 0).toFixed(2)} → Live: ₹${ltp.toFixed(2)})`
      }, `${postSign}${postNewsMove.toFixed(2)}% After News`)
    ))), \2'''

text, n2 = re.subn(pattern_card_pct, replacement_card_pct, text, count=1)
print(f'Match 2 (card pct wrap): {n2}')

# 3. Update CatalystCard timing row to show BOTH Day % and After News %
pattern_card_timing = r'(\/\*#__PURE__\*\/React\.createElement\("span",\s*null,\s*"\\u23F1\\uFE0F\s*",\s*sessionStatus\),)[\s\S]+?(\)\);[\s\S]+?className:\s*"cat-headline-compact")'

replacement_card_timing = r'''\1
      /*#__PURE__*/React.createElement("div", {
        style: { display: 'flex', alignItems: 'center', gap: '5px', fontWeight: 700 }
      },
        /*#__PURE__*/React.createElement("span", {
          style: { color: movePct > 0 ? '#16a34a' : movePct < 0 ? '#dc2626' : 'var(--text-muted)' }
        }, `Day: ${signPct}${movePct.toFixed(1)}%`),
        /*#__PURE__*/React.createElement("span", { style: { opacity: 0.6 } }, "·"),
        /*#__PURE__*/React.createElement("span", {
          style: { color: postNewsMove > 0 ? '#16a34a' : postNewsMove < 0 ? '#dc2626' : 'var(--text-muted)' }
        }, `After News: ${postSign}${postNewsMove.toFixed(2)}%`)
      )\2'''

text, n3 = re.subn(pattern_card_timing, replacement_card_timing, text, count=1)
print(f'Match 3 (card timing row): {n3}')

with open('public/js/scalping-app.js', 'w', encoding='utf-8') as f:
    f.write(text)

print('Done!')
