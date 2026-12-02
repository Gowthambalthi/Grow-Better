with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    content = f.read()

def show_context(kw, length=600):
    idx = 0
    while True:
        idx = content.find(kw, idx)
        if idx == -1: break
        print(f"=== {kw} ===")
        print(content[max(0, idx - 100):idx + length])
        print("-------------------")
        idx += len(kw) + 10

show_context("/market/sector-rotation")
show_context("/market/market-breadth")
show_context("/market/sector-leaders")
