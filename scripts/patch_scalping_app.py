with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    lines = f.readlines()

start_idx = -1
end_idx = -1
for i, l in enumerate(lines):
    if 'Single Unified Catalyst Action Row: Strictly [Buy %]' in l:
        start_idx = i
    if start_idx != -1 and '})()' in l and i > start_idx:
        end_idx = i
        break

assert start_idx != -1 and end_idx != -1, f"Indices not found: {start_idx}, {end_idx}"
print(f"Replacing lines {start_idx+1} to {end_idx+1}")

new_block = '''    /* Single Unified Catalyst Action Row: Strictly [Buy %] [How Much Moved] [PDF ↗] (Always displayed with high conviction and live move) */
    (() => {
      const isTapeRed = Number(c.dayMovePct != null ? c.dayMovePct : c.movePct != null ? c.movePct : 0) < 0;
      const isSellAction = isTapeRed || /sell|short|tape red|sold on tape/i.test(finalBtnLabel) || c.bias === "BEARISH" || c.direction === "DOWN" || isBear;
      let explicitPct = Number(c.confidence || c.probability || 0);
      if (!explicitPct || explicitPct <= 0) {
        explicitPct = getCatalystProbability(c) || 85;
      }
      const catEntry = Number(c.priceAtFiling || c.entryPrice || c.pivot || c.basePrice || c.price || ltp);
      const catLtp = Number(c.ltp || ltp || catEntry);
      const catPts = isSellAction ? catEntry - catLtp : catLtp - catEntry;
      const catPct = catEntry > 0 ? (catPts / catEntry) * 100 : 0;
      const moveIsPos = catPts >= 0 && !isTapeRed;
      const showArrowDown = isSellAction || isTapeRed || !moveIsPos;
      const meterColor = showArrowDown ? "#dc2626" : "#059669";
      let pdfUrl = c.url || c.pdfUrl || c.link || null;
      if (!pdfUrl && c.id && typeof c.id === "string" && c.id.includes("http")) {
        const match = c.id.match(/(https?:\\/\\/[^\\s"']+)/);
        if (match) pdfUrl = match[1];
      }
      if (!pdfUrl && c.attachment) {
        pdfUrl = c.attachment.startsWith("http") ? c.attachment : `https://nsearchives.nseindia.in/corporate/${c.attachment}`;
      }
      if (pdfUrl && typeof pdfUrl === "string") {
        pdfUrl = pdfUrl.trim();
        if (pdfUrl.startsWith("BSE:http")) pdfUrl = pdfUrl.slice(4);
        if (pdfUrl.startsWith("NSE:http")) pdfUrl = pdfUrl.slice(4);
        if (!pdfUrl.startsWith("http://") && !pdfUrl.startsWith("https://")) {
          pdfUrl = null;
        }
      }
      return /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "cat-action-summary-row",
          style: {
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            marginTop: "6px",
            padding: "3px 8px",
            background: "rgba(15, 23, 42, 0.02)",
            border: "1px solid var(--card-border, #e2e8f0)",
            borderRadius: "4px",
            gap: "6px",
            fontFamily: "'JetBrains Mono', monospace"
          }
        },
        /* 1. Buy/Sell Percentage / Conviction */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              display: "inline-flex",
              alignItems: "center",
              gap: "4px"
            }
          },
          /* @__PURE__ */ React.createElement(ArrowMeter, {
            percent: explicitPct,
            isDown: showArrowDown,
            color: meterColor,
            id: `cat-card-${c.symbol || "sym"}-${c.ts || "0"}`,
            size: 13
          }),
          /* @__PURE__ */ React.createElement("span", {
            style: {
              fontSize: "11px",
              fontWeight: 800,
              color: meterColor,
              lineHeight: 1
            }
          }, `${explicitPct}%`)
        ),
        /* 2. After News How Much Moved */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              background: moveIsPos ? "rgba(16, 185, 129, 0.12)" : "rgba(239, 68, 68, 0.12)",
              color: moveIsPos ? "#059669" : "#dc2626",
              border: moveIsPos ? "1px solid rgba(16, 185, 129, 0.25)" : "1px solid rgba(239, 68, 68, 0.25)",
              padding: "2px 6px",
              borderRadius: "4px",
              fontSize: "9.5px",
              fontWeight: 800,
              display: "inline-flex",
              alignItems: "center",
              gap: "3px"
            },
            title: `After news move: ${moveIsPos ? "+" : ""}${catPts.toFixed(1)} pts (${moveIsPos ? "+" : ""}${catPct.toFixed(1)}%)`
          },
          /* @__PURE__ */ React.createElement("span", { style: { fontSize: "8px" } }, moveIsPos ? "\\u25B2" : "\\u25BC"),
          /* @__PURE__ */ React.createElement("span", null, `${moveIsPos ? "+" : ""}${catPts.toFixed(1)} pts`),
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700 } }, `(${moveIsPos ? "+" : ""}${catPct.toFixed(1)}%)`)
        ),
        /* 3. Official PDF Link */
        pdfUrl ? /* @__PURE__ */ React.createElement(
          "a",
          {
            href: pdfUrl,
            target: "_blank",
            rel: "noopener noreferrer",
            className: "cat-pdf-link-btn",
            style: {
              display: "inline-flex",
              alignItems: "center",
              gap: "3px",
              fontSize: "10px",
              fontWeight: 700,
              color: "#2563eb",
              background: "rgba(37, 99, 235, 0.08)",
              border: "1px solid rgba(37, 99, 235, 0.25)",
              padding: "2px 7px",
              borderRadius: "4px",
              textDecoration: "none",
              whiteSpace: "nowrap",
              lineHeight: 1.2,
              cursor: "pointer"
            },
            title: "Open official exchange filing PDF / announcement"
          },
          /* @__PURE__ */ React.createElement("span", null, "PDF"),
          /* @__PURE__ */ React.createElement("span", { style: { fontSize: "9px" } }, "\\u2197")
        ) : /* @__PURE__ */ React.createElement(
          "span",
          {
            style: {
              fontSize: "9.5px",
              color: "var(--text-muted, #94a3b8)",
              padding: "2px 6px"
            }
          },
          "NSE"
        )
      );
    })()'''

lines[start_idx:end_idx+1] = [new_block + '\n']

# 2. Update stock-tick handler
for i, l in enumerate(lines):
    if 'top5Catalysts: prev.top5Catalysts.map((c) => {' in l:
        # replace the map block
        j = i + 1
        while j < len(lines) and 'return c;' not in lines[j]:
            j += 1
        # lines i to j+2 is the inner block
        inner = '''                    if (c.symbol && c.symbol.toUpperCase() === symUpper2) {
                      const postPts = c.priceAtFiling && c.priceAtFiling > 0 ? +(stock.ltp - c.priceAtFiling).toFixed(2) : (stock.change || 0);
                      const postPct = c.priceAtFiling && c.priceAtFiling > 0 ? +((postPts / c.priceAtFiling) * 100).toFixed(2) : (stock.changePct || 0);
                      return {
                        ...c,
                        ltp: stock.ltp,
                        price: stock.ltp,
                        change: stock.change != null ? stock.change : c.change,
                        movePct: stock.changePct != null ? stock.changePct : c.movePct,
                        dayMovePct: stock.changePct != null ? stock.changePct : c.dayMovePct,
                        postNewsMovePts: postPts,
                        postNewsMovePct: postPct
                      };
                    }
'''
        lines[i+1:j] = [inner]
        break

with open('public/js/scalping-app.js', 'w', encoding='utf-8') as f:
    f.writelines(lines)

print("Patch applied cleanly to public/js/scalping-app.js.")
