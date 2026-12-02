with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

target = '"gallery"'
idx = text.find(target)
while idx != -1:
    print(f'=== gallery at {idx} ===')
    print(text[max(0, idx-100):min(len(text), idx+200)])
    idx = text.find(target, idx+1)
