with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos = text.find('"Top Movers universe"')
# Look further back
print("Chars 6000 to 4000 before 'Top Movers universe':")
print(text[pos - 6000 : pos - 4000])
