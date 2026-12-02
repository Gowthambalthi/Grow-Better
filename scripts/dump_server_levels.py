with open('data/volumelens_dump/assets/useServerChartLevels-BXjk7Han.js', 'r', encoding='utf-8') as f:
    text = f.read()

print("useServerChartLevels length:", len(text))
for i in range(0, min(len(text), 9000), 1500):
    print(f"\n--- useServerChartLevels Chunk {i} ---")
    print(text[i:i+1500])
