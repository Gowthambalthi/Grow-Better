with open('common/market/swingCallLedger.js', 'r', encoding='utf-8') as f:
    text = f.read()

print("Length of swingCallLedger.js:", len(text))
for line in text.split('\n')[:70]:
    print(line)
