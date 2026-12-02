path = 'data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js'
with open(path, 'r', encoding='utf-8') as f:
    text = f.read()

target = 'function Wt(e){return e==="light"?is.light:is.dark}'
replacement = 'function Wt(e){return is.dark}'

if target in text:
    text = text.replace(target, replacement)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    print("SUCCESS: Updated Wt(e) in OrderBlocks-D09uk4Io.js to always use dark palette")
else:
    print("WARNING: target not found in OrderBlocks-D09uk4Io.js")
