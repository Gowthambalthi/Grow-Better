css = open('data/volumelens_dump/assets/OrderFlowV2-CpiSPb-m.css', 'r', encoding='utf-8').read()
html = open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8').read()

start_marker = '/* ==========================================================================\n   OrderFlow V2 Complete Production Pure-White Styles'
end_marker = '</style>'

idx_start = html.find(start_marker)
if idx_start != -1:
    idx_end = html.find(end_marker, idx_start)
    new_html = html[:idx_start] + css + '\n' + html[idx_end:]
    open('data/volumelens_dump/dashboard.html', 'w', encoding='utf-8').write(new_html)
    print("Replaced OrderFlowV2 CSS in dashboard.html successfully!")
else:
    print("Marker not found, injecting...")
    new_html = html.replace(end_marker, '\n' + css + '\n' + end_marker, 1)
    open('data/volumelens_dump/dashboard.html', 'w', encoding='utf-8').write(new_html)
    print("Injected into dashboard.html successfully!")
