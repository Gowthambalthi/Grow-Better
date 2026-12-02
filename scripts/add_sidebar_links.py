with open('src/scalping-app.jsx', 'r', encoding='utf-8') as f:
    text = f.read()

target = '  })), /*#__PURE__*/React.createElement("span", null, "Dashboard")),'

replacement = '''  })), /*#__PURE__*/React.createElement("span", null, "Dashboard")),

  /* VolumeLens Dashboard 2 */
  /*#__PURE__*/React.createElement("a", {
    className: "nav-item",
    href: "/dashboard2.html",
    title: "VolumeLens Institutional Terminal (Dashboard 2)",
    style: { color: '#00b4d8' }
  }, /*#__PURE__*/React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round"
  }, /*#__PURE__*/React.createElement("circle", { cx: "11", cy: "11", r: "8" }),
     /*#__PURE__*/React.createElement("line", { x1: "21", y1: "21", x2: "16.65", y2: "16.65" }),
     /*#__PURE__*/React.createElement("line", { x1: "11", y1: "8", x2: "11", y2: "14" }),
     /*#__PURE__*/React.createElement("line", { x1: "8", y1: "11", x2: "14", y2: "11" })
  ), /*#__PURE__*/React.createElement("span", null, "🎯 VolumeLens")),

  /* Stock Delivery & CVD Lens */
  /*#__PURE__*/React.createElement("a", {
    className: "nav-item",
    href: "/stock-lens.html?symbol=INFY",
    title: "Stock Delivery %, 20D History and Order Flow Lens",
    style: { color: '#10b981' }
  }, /*#__PURE__*/React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round"
  }, /*#__PURE__*/React.createElement("line", { x1: "18", y1: "20", x2: "18", y2: "10" }),
     /*#__PURE__*/React.createElement("line", { x1: "12", y1: "20", x2: "12", y2: "4" }),
     /*#__PURE__*/React.createElement("line", { x1: "6", y1: "20", x2: "6", y2: "14" })
  ), /*#__PURE__*/React.createElement("span", null, "📦 Stock Lens")),'''

if target in text:
    text = text.replace(target, replacement, 1)
    with open('src/scalping-app.jsx', 'w', encoding='utf-8') as f:
        f.write(text)
    print("Successfully added VolumeLens & Stock Lens links to Sidebar!")
else:
    print("Target not found in src/scalping-app.jsx!")
