with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('/* Order Flow Indicators Legend (Folded Horizontal Badges) */')
print(text[idx:idx+3500])
