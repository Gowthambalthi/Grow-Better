with open('data/volumelens_dump/assets/SmartMoney-v3.js', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('AI PREDICTION:')
print(c[idx-50:idx+800])
