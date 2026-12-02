with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

# Replace the top-bar and ohlc rules in master-all-white-fitting-overrides
old_block = """/* 5. TOP CHART CONTROL BAR: 38px unified row */
      .nexus-chart-container .nexus-top-bar {
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        justify-content: flex-end !important;
        height: 38px !important;
        max-height: 38px !important;
        position: absolute !important;
        top: 0 !important;
        left: 0 !important;
        right: 0 !important;
        z-index: 20 !important;
        background: #ffffff !important;
        border-bottom: 1px solid #e2e8f0 !important;
        padding: 0 10px !important;
        gap: 6px !important;
      }

      /* Left & Center section of the 38px chart top bar: OHLC & Timeframe */
      .nexus-chart-container .nexus-ohlc-overlay {
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        gap: 8px !important;
        position: absolute !important;
        top: 0 !important;
        left: 8px !important;
        height: 38px !important;
        z-index: 22 !important;
        background: transparent !important;
        pointer-events: auto !important;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
      }"""

new_block = """/* 5. TOP CHART CONTROL BAR: Clean 2-Row Separation */
      /* Row 1: Order Flow Toolbar on left + AI section on right */
      .nexus-chart-container .nexus-top-bar {
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        justify-content: space-between !important;
        height: 36px !important;
        max-height: 36px !important;
        position: absolute !important;
        top: 0 !important;
        left: 0 !important;
        right: 0 !important;
        z-index: 20 !important;
        background: #ffffff !important;
        border-bottom: 1px solid #e2e8f0 !important;
        padding: 0 10px !important;
        gap: 8px !important;
      }

      /* Row 2: Symbol + Timeframe + Indicators + Full OHLC Readout */
      .nexus-chart-container .nexus-ohlc-overlay {
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        gap: 8px !important;
        position: absolute !important;
        top: 36px !important;
        left: 0 !important;
        right: 0 !important;
        height: 32px !important;
        max-height: 32px !important;
        z-index: 22 !important;
        background: rgba(255, 255, 255, 0.97) !important;
        border-bottom: 1px solid #f1f5f9 !important;
        padding: 0 10px !important;
        max-width: 100% !important;
        pointer-events: auto !important;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
      }"""

if old_block in text:
    text = text.replace(old_block, new_block, 1)
    print("Replaced old_block with 2-row layout!")
else:
    print("old_block not found exactly!")

# Update compact legend top offset to 72px so it sits below Row 2
legend_old = """/* Compact Indicators Legend (Volume, Delta, Big Trades, Footprint, VWAP) floating at top-left of canvas */
      .compact-legend,
      .nexus-chart-container .compact-legend,
      [data-testid="compact-legend"] {
        position: absolute !important;
        top: 44px !important;
        left: 10px !important;"""

legend_new = """/* Compact Indicators Legend (Volume, Delta, Big Trades, Footprint, VWAP) floating at top-left of canvas */
      .compact-legend,
      .nexus-chart-container .compact-legend,
      [data-testid="compact-legend"] {
        position: absolute !important;
        top: 72px !important;
        left: 8px !important;"""

if legend_old in text:
    text = text.replace(legend_old, legend_new, 1)
    print("Updated compact-legend to top: 72px!")
else:
    print("legend_old not found exactly!")

# Update second occurrence of compact-legend
legend_old2 = """top: 44px !important;
        left: 12px !important;
        z-index: 15 !important;
        display: inline-flex !important;
        flex-direction: row !important;
        align-items: center !important;
        gap: 5px !important;"""

legend_new2 = """top: 72px !important;
        left: 8px !important;
        z-index: 25 !important;
        display: inline-flex !important;
        flex-direction: row !important;
        align-items: center !important;
        gap: 6px !important;"""

if legend_old2 in text:
    text = text.replace(legend_old2, legend_new2, 1)
    print("Updated second compact-legend!")
else:
    print("legend_old2 not found!")

# Also remove the max-width: 58% on .nexus-ohlc-overlay in desktop refinements
refinement_old = """.nexus-chart-container .nexus-ohlc-overlay {
        max-width: 58% !important;
        white-space: nowrap !important;
        overflow: hidden !important;
      }"""

refinement_new = """.nexus-chart-container .nexus-ohlc-overlay {
        max-width: 100% !important;
        white-space: nowrap !important;
        overflow: hidden !important;
      }"""

if refinement_old in text:
    text = text.replace(refinement_old, refinement_new, 1)
    print("Updated refinement max-width to 100%!")
else:
    print("refinement_old not found!")

with open('data/volumelens_dump/dashboard.html', 'w', encoding='utf-8') as f:
    f.write(text)

print("Saved dashboard.html!")
