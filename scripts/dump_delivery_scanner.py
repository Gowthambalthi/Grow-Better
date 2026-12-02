with open('data/volumelens_dump/assets/DeliveryScanner-BFNdyzOj.js', 'r', encoding='utf-8') as f:
    text = f.read()

for i in range(0, len(text), 1500):
    print(f"\n--- Chunk {i} ---")
    print(text[i:i+1500])
