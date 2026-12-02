with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = 177472
idx2 = text.find('La', idx+100)
while idx2 != -1:
    print(f'La at {idx2}: {text[idx2-20:idx2+60]}')
    idx2 = text.find('La', idx2+1)
