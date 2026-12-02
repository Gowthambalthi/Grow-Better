html = open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8').read()

target = 'window.dispatchEvent(new CustomEvent("volumelens:theme", { detail: { theme: "light" } }));'
code_to_add = '''window.dispatchEvent(new CustomEvent("volumelens:theme", { detail: { theme: "light" } }));
        localStorage.setItem("vl_chart_side_panel", JSON.stringify({ open: true, tab: "ai" }));
        try {
          const p = JSON.parse(localStorage.getItem("ofv2_panels_v3") || "null");
          if (p && p.left && p.left.tabs && p.left.tabs.length > 0) {
            p.left.tabs = [];
            p.left.active = null;
            localStorage.setItem("ofv2_panels_v3", JSON.stringify(p));
          }
        } catch(e) {}'''

if code_to_add not in html:
    new_html = html.replace(target, code_to_add, 1)
    open('data/volumelens_dump/dashboard.html', 'w', encoding='utf-8').write(new_html)
    print("Updated script in dashboard.html successfully!")
else:
    print("Already updated.")
