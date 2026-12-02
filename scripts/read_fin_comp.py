with open('common/news/financialComparison.js', 'r', encoding='utf-8') as f:
    text = f.read()

print("Length of financialComparison.js:", len(text))
for line in text.split('\n')[:80]:
    print(line)
