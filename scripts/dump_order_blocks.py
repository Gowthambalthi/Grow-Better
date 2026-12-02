with open('data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js', 'r', encoding='utf-8') as f:
    text = f.read()

print("OrderBlocks length:", len(text))
for i in range(0, min(len(text), 6000), 1500):
    print(f"\n--- OrderBlocks Chunk {i} ---")
    print(text[i:i+1500])
