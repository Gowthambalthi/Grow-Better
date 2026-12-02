with open('public/final.html', 'r', encoding='utf-8') as f:
    text = f.read()

print("Length of final.html:", len(text))
for line in text.split('\n')[:50]:
    print(line)
