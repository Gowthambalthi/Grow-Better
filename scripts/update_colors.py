txt = open('data/volumelens_dump/assets/colors-DDdR59QW.js', 'r', encoding='utf-8').read()
# Replace `const n={...}` with light colors
old_n = 'const n={background:"#000000"'
if old_n in txt:
    # replace n's background with #ffffff and grid with light grid
    new_txt = txt.replace('background:"#000000"', 'background:"#ffffff"').replace('grid:"rgba(42, 46, 57, 0.5)"', 'grid:"rgba(42, 46, 57, 0.08)"').replace('axisText:"#d1d4dc"', 'axisText:"#787b86"').replace('axisBorder:"#333333"', 'axisBorder:"#e0e3eb"')
    open('data/volumelens_dump/assets/colors-DDdR59QW.js', 'w', encoding='utf-8').write(new_txt)
    print("Updated colors-DDdR59QW.js: background is now #ffffff permanently!")
else:
    print("Already updated or pattern not found.")
