with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos = text.find('RUNNING ZONE')
if pos != -1:
    print("Found RUNNING ZONE at", pos)
    print(text[max(0, pos-400):min(len(text), pos+3000)])
