html = open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8').read()
target = 'localStorage.setItem("vl_chart_side_panel", JSON.stringify({ open: true, tab: "ai" }));'
replacement = 'localStorage.setItem("vl_chart_side_panel", JSON.stringify({ open: true, tab: "ai" }));\n        localStorage.setItem("nexus-axes-hidden", "false");'

if target in html and 'nexus-axes-hidden' not in html:
    new_html = html.replace(target, replacement, 1)
    open('data/volumelens_dump/dashboard.html', 'w', encoding='utf-8').write(new_html)
    print("Added nexus-axes-hidden false to startup script!")
else:
    print("Already added.")
