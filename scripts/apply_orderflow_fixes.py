with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    html = f.read()

# 1. Fix root ofv2 rules so they only match div.ofv2 and main .ofv2, not portal spans
rule1_old = """/* Root ofv2 Frame */
.ofv2 {
  display: flex !important;
  flex-direction: column !important;
  width: 100% !important;
  height: 100vh !important;
  max-height: 100vh !important;
  overflow: hidden !important;
  background: #ffffff !important;
  color: #0f172a !important;
}"""

rule1_new = """/* Root ofv2 Frame */
div.ofv2,
main .ofv2 {
  display: flex !important;
  flex-direction: column !important;
  width: 100% !important;
  height: 100vh !important;
  max-height: 100vh !important;
  overflow: hidden !important;
  background: #ffffff !important;
  color: #0f172a !important;
}
span.ofv2 {
  display: contents !important;
  width: auto !important;
  height: auto !important;
  max-width: none !important;
  max-height: none !important;
  background: transparent !important;
  position: static !important;
  overflow: visible !important;
}"""

if rule1_old in html:
    html = html.replace(rule1_old, rule1_new, 1)
    print("Fixed rule1 (.ofv2 root)")
else:
    print("rule1_old not matched exactly, checking substring")

rule2_old = """/* 2. ROOT OFV2 FRAME: Topbar + Ticker + Workspace */
      .ofv2 {
        width: 100vw !important;
        max-width: 100vw !important;
        height: 100vh !important;
        max-height: 100vh !important;
        overflow: hidden !important;
        background: #ffffff !important;
        color: #0f172a !important;
      }"""

rule2_new = """/* 2. ROOT OFV2 FRAME: Topbar + Ticker + Workspace */
      div.ofv2,
      main .ofv2 {
        width: 100vw !important;
        max-width: 100vw !important;
        height: 100vh !important;
        max-height: 100vh !important;
        overflow: hidden !important;
        background: #ffffff !important;
        color: #0f172a !important;
      }
      span.ofv2 {
        display: contents !important;
        width: auto !important;
        height: auto !important;
        max-width: none !important;
        max-height: none !important;
        background: transparent !important;
        position: static !important;
        overflow: visible !important;
      }"""

if rule2_old in html:
    html = html.replace(rule2_old, rule2_new, 1)
    print("Fixed rule2 (master overrides .ofv2)")
else:
    print("rule2_old not matched exactly, checking substring")

# 2. Add nxt-toolbar and topbar/ohlc precision rules to master-all-white-fitting-overrides
fitting_tag = '<style id="master-all-white-fitting-overrides">'
new_fitting_styles = """<style id="master-all-white-fitting-overrides">
      /* RESET PORTAL SPANS IN TOPSTRIP */
      span.ofv2 {
        display: contents !important;
        width: auto !important;
        height: auto !important;
        max-width: none !important;
        max-height: none !important;
        background: transparent !important;
        position: static !important;
        overflow: visible !important;
      }

      /* HIDE DECORATIVE OVERFLOW TEXT IN ORDER FLOW TOOLS */
      .nxt-toolbar-legend {
        display: none !important;
      }

      /* ORDER FLOW QUICK BUTTONS HORIZONTAL FIT */
      .nexus-top-bar .nxt-toolbar {
        display: inline-flex !important;
        flex-direction: row !important;
        align-items: center !important;
        gap: 4px !important;
        margin: 0 !important;
        padding: 0 !important;
        height: 28px !important;
        max-height: 28px !important;
        overflow: hidden !important;
      }
      .nexus-top-bar .nxt-toolbar-section {
        display: inline-flex !important;
        flex-direction: row !important;
        align-items: center !important;
        gap: 3px !important;
        height: 28px !important;
      }
      .nexus-top-bar .nxt-toolbar-btn-wrapper {
        display: inline-flex !important;
        align-items: center !important;
        height: 26px !important;
      }
      .nexus-top-bar .nxt-toolbar-btn {
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        height: 24px !important;
        min-width: 24px !important;
        padding: 1px 6px !important;
        font-size: 11px !important;
        font-weight: 600 !important;
        border-radius: 4px !important;
        border: 1px solid #cbd5e1 !important;
        background: #f8fafc !important;
        color: #0f172a !important;
        cursor: pointer !important;
      }
      .nexus-top-bar .nxt-toolbar-btn.active {
        background: #e0f2fe !important;
        border-color: #0284c7 !important;
        color: #0284c7 !important;
        font-weight: 700 !important;
      }
"""

if fitting_tag in html:
    html = html.replace(fitting_tag, new_fitting_styles, 1)
    print("Injected nxt-toolbar and portal span resets into master overrides")

with open('data/volumelens_dump/dashboard.html', 'w', encoding='utf-8') as f:
    f.write(html)

print("Saved updated dashboard.html successfully!")
