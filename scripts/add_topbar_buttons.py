with open('src/scalping-app.jsx', 'r', encoding='utf-8') as f:
    text = f.read()

target = '        }, "Cash Available"),\n        /*#__PURE__*/React.createElement("div", {\n          className: "pill-main-val",\n          style: { textAlign: \'center\', fontWeight: 500, fontSize: \'13.5px\' }\n        }, "₹0.00")\n      ),'

replacement = '''        }, "Cash Available"),
        /*#__PURE__*/React.createElement("div", {
          className: "pill-main-val",
          style: { textAlign: 'center', fontWeight: 500, fontSize: '13.5px' }
        }, "₹0.00")
      ),

      /* VolumeLens Terminal Switcher */
      /*#__PURE__*/React.createElement("a", {
        href: "/dashboard2.html",
        className: "topbar-stacked-pill",
        title: "Launch VolumeLens Institutional Terminal (Dashboard 2)",
        style: {
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          justifyContent: 'center',
          textDecoration: 'none',
          background: 'rgba(0, 180, 216, 0.08)',
          border: '1px solid rgba(0, 180, 216, 0.35)',
          padding: '4px 10px',
          borderRadius: '6px'
        }
      },
        /*#__PURE__*/React.createElement("div", {
          className: "pill-title",
          style: { textAlign: 'center', fontWeight: 700, fontSize: '10px', color: '#00b4d8' }
        }, "🎯 VolumeLens"),
        /*#__PURE__*/React.createElement("div", {
          className: "pill-main-val",
          style: { textAlign: 'center', fontWeight: 700, fontSize: '12px', color: '#0284c7' }
        }, "Dashboard 2")
      ),

      /* Stock Delivery Lens */
      /*#__PURE__*/React.createElement("a", {
        href: "/stock-lens.html?symbol=INFY",
        className: "topbar-stacked-pill",
        title: "Stock Delivery %, 20D History and Order Flow Lens",
        style: {
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          justifyContent: 'center',
          textDecoration: 'none',
          background: 'rgba(16, 185, 129, 0.08)',
          border: '1px solid rgba(16, 185, 129, 0.35)',
          padding: '4px 10px',
          borderRadius: '6px'
        }
      },
        /*#__PURE__*/React.createElement("div", {
          className: "pill-title",
          style: { textAlign: 'center', fontWeight: 700, fontSize: '10px', color: '#10b981' }
        }, "📦 Stock Lens"),
        /*#__PURE__*/React.createElement("div", {
          className: "pill-main-val",
          style: { textAlign: 'center', fontWeight: 700, fontSize: '12px', color: '#059669' }
        }, "Delivery and CVD")
      ),'''

if target in text:
    text = text.replace(target, replacement, 1)
    with open('src/scalping-app.jsx', 'w', encoding='utf-8') as f:
        f.write(text)
    print('Successfully inserted VolumeLens buttons into Topbar!')
else:
    target_crlf = target.replace('\n', '\r\n')
    if target_crlf in text:
        text = text.replace(target_crlf, replacement.replace('\n', '\r\n'), 1)
        with open('src/scalping-app.jsx', 'w', encoding='utf-8') as f:
            f.write(text)
        print('Successfully inserted VolumeLens buttons into Topbar with CRLF!')
    else:
        print('Target pattern not found!')
