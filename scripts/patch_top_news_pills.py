# scripts/patch_top_news_pills.py
with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    lines = f.readlines()

start_idx = None
end_idx = None
for i, l in enumerate(lines):
    if 'className: "top-news-price"' in l:
        start_idx = i
    if start_idx is not None and 'className: `top-news-trade-pill ${pillClass}`' in l:
        end_idx = i
        break

print('Found start_idx:', start_idx, 'end_idx:', end_idx)
if start_idx is not None and end_idx is not None:
    replacement_lines = [
        '      className: "top-news-price"\n',
        '    }, `₹${ltp.toFixed(2)}`), /*#__PURE__*/React.createElement("span", {\n',
        '      style: {\n',
        '        fontSize: \'11px\',\n',
        '        fontWeight: 800,\n',
        '        color: movePct > 0 ? \'#16a34a\' : movePct < 0 ? \'#dc2626\' : \'#64748b\',\n',
        '        background: movePct > 0 ? \'rgba(22, 163, 74, 0.12)\' : movePct < 0 ? \'rgba(220, 38, 38, 0.12)\' : \'rgba(100, 116, 139, 0.12)\',\n',
        '        padding: \'1px 5px\',\n',
        '        borderRadius: \'4px\',\n',
        '        fontVariantNumeric: \'tabular-nums\',\n',
        '        whiteSpace: \'nowrap\'\n',
        '      },\n',
        '      title: `Full Day session move from 09:15 open: ${signPct}${movePct.toFixed(2)}%`\n',
        '    }, `${signPct}${movePct.toFixed(1)}% Day`), /*#__PURE__*/React.createElement("span", {\n',
        '      style: {\n',
        '        fontSize: \'11px\',\n',
        '        fontWeight: 800,\n',
        '        color: postNewsMove > 0 ? \'#16a34a\' : postNewsMove < 0 ? \'#dc2626\' : \'#64748b\',\n',
        '        background: postNewsMove > 0 ? \'rgba(22, 163, 74, 0.15)\' : postNewsMove < 0 ? \'rgba(220, 38, 38, 0.15)\' : \'rgba(100, 116, 139, 0.12)\',\n',
        '        border: `1px solid ${postNewsMove > 0 ? \'rgba(22, 163, 74, 0.35)\' : postNewsMove < 0 ? \'rgba(220, 38, 38, 0.35)\' : \'rgba(100, 116, 139, 0.25)\'}`,\n',
        '        padding: \'1px 5px\',\n',
        '        borderRadius: \'4px\',\n',
        '        fontVariantNumeric: \'tabular-nums\',\n',
        '        whiteSpace: \'nowrap\'\n',
        '      },\n',
        '      title: `After-News Move: ${postSign}${postNewsMove.toFixed(2)}% after announcement (Filing Price: ₹${Number(c.priceAtFiling || ltp || 0).toFixed(2)} → Live: ₹${ltp.toFixed(2)})`\n',
        '    }, `${postSign}${postNewsMove.toFixed(1)}% After News`), /*#__PURE__*/React.createElement("span", {\n'
    ]
    new_lines = lines[:start_idx] + replacement_lines + lines[end_idx:]
    with open('public/js/scalping-app.js', 'w', encoding='utf-8') as f:
        f.writelines(new_lines)
    print('SUCCESS')
