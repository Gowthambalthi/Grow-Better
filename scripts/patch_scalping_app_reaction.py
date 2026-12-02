# scripts/patch_scalping_app_reaction.py
with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    content = f.read()

content_norm = content.replace('\r\n', '\n')

old_card_pct = """  }, /*#__PURE__*/React.createElement("div", {
    className: "cat-pct-wrap",
    style: {
      display: 'flex',
      alignItems: 'center',
      gap: '5px'
    }
  }, /*#__PURE__*/React.createElement("span", {
    className: `cat-pct-badge ${hasPostNewsMove ? postClass : pctClass}`,
    title: hasPostNewsMove
      ? `Post-News Reaction: Stock moved ${postSign}${postNewsMove.toFixed(2)}% after this announcement was published (Price at filing: \u20B9${Number(c.priceAtFiling || ltp || 0).toFixed(2)} \xB7 Full Day Move: ${signPct}${movePct.toFixed(2)}%)`
      : `Day Move: ${signPct}${movePct.toFixed(2)}%`
  }, hasPostNewsMove ? `${postSign}${postNewsMove.toFixed(2)}% Post-News` : (Math.abs(movePct) >= 0.10 ? `${signPct}${movePct.toFixed(1)}% Day` : '0.0% Just Filed')))),"""

new_card_pct = """  }, /*#__PURE__*/React.createElement("div", {
    className: "cat-pct-wrap",
    style: {
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'flex-end',
      gap: '2px'
    }
  }, /*#__PURE__*/React.createElement("span", {
    className: `cat-pct-badge ${postClass}`,
    title: `Post-News Reaction: Stock moved ${postSign}${postNewsMove.toFixed(2)}% after announcement (Filing Price: \u20B9${Number(c.priceAtFiling || ltp || 0).toFixed(2)} \xB7 Full Day Move: ${signPct}${movePct.toFixed(2)}%)`
  }, `${postSign}${postNewsMove.toFixed(2)}% Post-News`), /*#__PURE__*/React.createElement("span", {
    style: {
      fontSize: '9.5px',
      color: 'var(--text-muted, #64748b)',
      fontWeight: 600
    }
  }, `Day: ${signPct}${movePct.toFixed(1)}%`))),"""

old_card_timing = """    return /*#__PURE__*/React.createElement("div", {
      style: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        fontSize: '9.5px',
        padding: '2px 5px',
        borderRadius: '4px',
        background: 'rgba(0,0,0,0.03)',
        border: '1px solid var(--card-border, #f1f5f9)',
        margin: '1px 0 3px',
        color: 'var(--text-muted)'
      }
    }, /*#__PURE__*/React.createElement("span", null, "\\u23F1\\uFE0F ", c.reactionTimeStatus || sessionStatus), /*#__PURE__*/React.createElement("span", {
      style: {
        fontWeight: 700,
        color: hasPostNewsMove ? (postNewsMove > 0 ? '#16a34a' : '#dc2626') : (movePct > 0 ? '#16a34a' : movePct < 0 ? '#dc2626' : 'var(--text-muted)')
      }
    }, c.reactionMoveText || (hasPostNewsMove ? `${postSign}${postNewsMove.toFixed(2)}% Post-News` : (Math.abs(movePct) >= 0.10 ? `Day: ${signPct}${movePct.toFixed(2)}%` : '0.0% Just Filed'))));"""

new_card_timing = """    return /*#__PURE__*/React.createElement("div", {
      style: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        fontSize: '9.5px',
        padding: '2px 5px',
        borderRadius: '4px',
        background: 'rgba(0,0,0,0.03)',
        border: '1px solid var(--card-border, #f1f5f9)',
        margin: '1px 0 3px',
        color: 'var(--text-muted)'
      }
    }, /*#__PURE__*/React.createElement("span", null, "\\u23F1\\uFE0F ", sessionStatus), /*#__PURE__*/React.createElement("span", {
      style: {
        fontWeight: 700,
        color: postNewsMove > 0 ? '#16a34a' : postNewsMove < 0 ? '#dc2626' : 'var(--text-muted)'
      }
    }, `${postSign}${postNewsMove.toFixed(2)}% Post-News`));"""

matches = 0
if old_card_pct in content_norm:
    content_norm = content_norm.replace(old_card_pct, new_card_pct, 1)
    matches += 1
else:
    print('WARN: old_card_pct not found')

if old_card_timing in content_norm:
    content_norm = content_norm.replace(old_card_timing, new_card_timing, 1)
    matches += 1
else:
    print('WARN: old_card_timing not found')

with open('public/js/scalping-app.js', 'w', encoding='utf-8') as f:
    f.write(content_norm.replace('\n', '\r\n'))

print(f'Done with {matches}/2 matches replaced.')
