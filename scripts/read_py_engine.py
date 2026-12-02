with open('scripts/institutional_catalyst_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

print("Length of institutional_catalyst_engine.py:", len(text))
for line in text.split('\n')[:80]:
    print(line)
