with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos_ga = text.rfind('Ga=')
if pos_ga == -1:
    pos_ga = text.rfind('function Ga')
if pos_ga == -1:
    pos_ga = text.rfind('const Ga')

print("Ga definition at", pos_ga)
print(text[pos_ga:pos_ga+1500])
