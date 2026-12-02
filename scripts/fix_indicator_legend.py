with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Fix .nexus-indicator-legend by removing top and left overrides so inline styles work
old_legend = """/* FIX NEXUS INDICATOR LEGEND SIZING & BACKGROUND (PREVENT CANVAS OCCLUSION) */
      .nexus-indicator-legend {
        position: absolute !important;
        top: 44px !important;
        left: 10px !important;
        z-index: 15 !important;
        display: flex !important;
        flex-direction: column !important;
        align-items: flex-start !important;
        gap: 2px !important;
        width: auto !important;
        max-width: 220px !important;
        background: transparent !important;
        pointer-events: auto !important;
      }"""

new_legend = """/* FIX NEXUS INDICATOR LEGEND SIZING & BACKGROUND (PREVENT CANVAS OCCLUSION) */
      .nexus-indicator-legend {
        position: absolute !important;
        z-index: 15 !important;
        display: flex !important;
        flex-direction: column !important;
        align-items: flex-start !important;
        gap: 2px !important;
        width: auto !important;
        max-width: 240px !important;
        background: transparent !important;
        pointer-events: auto !important;
      }"""

if old_legend in text:
    text = text.replace(old_legend, new_legend, 1)
    print("Fixed .nexus-indicator-legend!")
else:
    print("old_legend not matched exactly!")

# 2. Add .ofv2-tabstrip nowrap rule to prevent overflowing
tabstrip_rule = """
      /* OFV2 TABSTRIP SINGLE LINE CLEAN FIT */
      .ofv2-tabstrip {
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        flex-wrap: nowrap !important;
        height: 36px !important;
        max-height: 36px !important;
        overflow-x: auto !important;
        overflow-y: hidden !important;
        scrollbar-width: none !important;
      }
      .ofv2-ptab {
        display: inline-flex !important;
        align-items: center !important;
        height: 28px !important;
        white-space: nowrap !important;
      }
"""

if '</style>' in text:
    last_style = text.rfind('</style>')
    text = text[:last_style] + tabstrip_rule + text[last_style:]
    print("Added .ofv2-tabstrip rule!")

with open('data/volumelens_dump/dashboard.html', 'w', encoding='utf-8') as f:
    f.write(text)

print("Saved dashboard.html!")
