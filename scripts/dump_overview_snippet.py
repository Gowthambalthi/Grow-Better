with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos = text.find('/sector-map/overview')
print("Snippet around /sector-map/overview:")
print(text[max(0, pos-100):min(len(text), pos+1500)])
