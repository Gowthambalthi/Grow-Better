with open('data/volumelens_dump/assets/OrderFlow-79MJWPzI.js', 'r', encoding='utf-8') as f:
    text = f.read()

print("OrderFlow-79MJWPzI length:", len(text))
for i in range(0, min(len(text), 9000), 1500):
    print(f"\n--- OrderFlow Chunk {i} ---")
    print(text[i:i+1500])
