for path in ['data/volumelens_dump/assets/OrderFlowV2-CpiSPb-m.css', 'data/volumelens_dump/assets/OrderFlowV2-CTcv2myo.css', 'data/volumelens_dump/dashboard.html']:
    txt = open(path, 'r', encoding='utf-8').read()
    target = '''.nexus-chart-container canvas {
  background: #ffffff !important;
}'''
    replacement = '''.nexus-chart-container {
  background: #ffffff !important;
}
.nexus-chart-container canvas {
  background: transparent !important;
}
.nexus-chart-container canvas.nexus-grid {
  background: #ffffff !important;
}'''
    if target in txt:
        new_txt = txt.replace(target, replacement)
        open(path, 'w', encoding='utf-8').write(new_txt)
        print(f"Fixed canvas transparency in {path}!")
    else:
        print(f"Target not found in {path}")
