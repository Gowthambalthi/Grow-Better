with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

terms = ['coin', 'coins', 'cost', 'unlock', '10', 'token', 'feature']
for t in terms:
    pos = 0
    count = 0
    while True:
        idx = text.lower().find(t, pos)
        if idx == -1 or count >= 5:
            break
        print(f"Term '{t}' at {idx}: {text[max(0, idx-40):min(len(text), idx+100)]}")
        pos = idx + len(t) + 1
        count += 1
