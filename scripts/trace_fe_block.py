with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos_fe = text.find('fe.map(')
print("fe.map block:")
print(text[pos_fe:pos_fe+2000])
