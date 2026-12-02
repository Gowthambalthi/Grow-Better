css_to_add = open('data/volumelens_dump/assets/OrderFlowV2-CpiSPb-m.css', 'r', encoding='utf-8').read()
html = open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8').read()

target = '</style>'
if '/* ==========================================================================\n   OrderFlow V2 Complete Production Pure-White Styles' not in html:
    new_html = html.replace(target, '\n' + css_to_add + '\n' + target, 1)
    open('data/volumelens_dump/dashboard.html', 'w', encoding='utf-8').write(new_html)
    print("Injected OrderFlowV2 CSS into dashboard.html successfully!")
else:
    print("Already injected.")
