# scripts/patch_app_regex.py
import re

with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Patch CatalystCard percentage badge (cat-pct-wrap)
pattern1 = r'(\/\*#__PURE__\*\/React\.createElement\("div",\s*\{\s*className:\s*"cat-pct-wrap"[^}]+style:\s*\{[^}]+\}\s*\},)(\s*\/\*#__PURE__\*\/React\.createElement\("span",\s*\{\s*className:\s*`cat-pct-badge \$\{hasPostNewsMove \? postClass : pctClass\}`[\s\S]+?0\.0% Just Filed\'\)\)\)\)),'

replacement1 = r'''\1
    /*#__PURE__*/React.createElement("div", {
      style: { display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '2px' }
    },
      /*#__PURE__*/React.createElement("span", {
        className: `cat-pct-badge ${postClass}`,
        title: `Post-News Reaction: Stock moved ${postSign}${postNewsMove.toFixed(2)}% after announcement (Filing Price: ₹${Number(c.priceAtFiling || ltp || 0).toFixed(2)} · Full Day Move: ${signPct}${movePct.toFixed(2)}%)`
      }, `${postSign}${postNewsMove.toFixed(2)}% Post-News`),
      /*#__PURE__*/React.createElement("span", {
        style: { fontSize: '9.5px', color: 'var(--text-muted, #64748b)', fontWeight: 600 }
      }, `Day: ${signPct}${movePct.toFixed(1)}%`)
    ))),'''

text, n1 = re.subn(pattern1, replacement1, text, count=1)
print(f'Match 1 (card pct badge): {n1}')

# 2. Patch CatalystCard reaction timing line
pattern2 = r'(\/\*#__PURE__\*\/React\.createElement\("span",\s*null,\s*"\\u23F1\\uFE0F\s*",\s*)(c\.reactionTimeStatus\s*\|\|\s*sessionStatus)(\),[\s\S]+?c\.reactionMoveText\s*\|\|[\s\S]+?0\.0% Just Filed\'\)\)\)\);)'

replacement2 = r'''\1sessionStatus),
      /*#__PURE__*/React.createElement("span", {
        style: {
          fontWeight: 700,
          color: postNewsMove > 0 ? '#16a34a' : postNewsMove < 0 ? '#dc2626' : 'var(--text-muted)'
        }
      }, `${postSign}${postNewsMove.toFixed(2)}% Post-News`)));'''

text, n2 = re.subn(pattern2, replacement2, text, count=1)
print(f'Match 2 (card timing line): {n2}')

with open('public/js/scalping-app.js', 'w', encoding='utf-8') as f:
    f.write(text)

print('Done!')
