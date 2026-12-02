with open('src/scalping-app.jsx', 'r', encoding='utf-8') as f:
    text = f.read()

target = "/* Legs Table */"
banner_code = """/* 09:20 Fixed Snapshot Banner */
          /*#__PURE__*/React.createElement("div", {
            style: {
              background: 'rgba(16, 185, 129, 0.07)',
              border: '1px solid rgba(16, 185, 129, 0.25)',
              borderRadius: '6px',
              padding: '6px 10px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '6px',
              marginBottom: '6px'
            }
          },
            /*#__PURE__*/React.createElement("div", {
              style: { display: 'flex', alignItems: 'center', gap: '6px' }
            },
              /*#__PURE__*/React.createElement("span", { style: { fontSize: '13px' } }, "🔒"),
              /*#__PURE__*/React.createElement("span", {
                style: { fontSize: '11px', fontWeight: 800, color: '#059669' }
              }, "09:20 AM EXECUTION LOCKED"),
              /*#__PURE__*/React.createElement("span", {
                style: { fontSize: '9.5px', color: 'var(--text-muted, #64748b)' }
              }, "(Only 09:20 trade taken · No trades after 09:20 AM)")
            ),
            /*#__PURE__*/React.createElement("div", {
              style: { fontSize: '11px', fontWeight: 700, color: 'var(--text, #0f172a)' }
            },
              "09:20 Entry Spot: ",
              /*#__PURE__*/React.createElement("b", null, `₹${Number(c.entrySpot || c.spotPrice || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`)
            )
          ),

          /* Legs Table */"""

if '09:20 AM EXECUTION LOCKED' not in text:
    text = text.replace(target, banner_code, 1) # Replace first occurrence in card
    with open('src/scalping-app.jsx', 'w', encoding='utf-8') as f:
        f.write(text)
    print('Inserted 09:20 Fixed Snapshot Banner into Strangle Cards')
else:
    print('Banner already present')
