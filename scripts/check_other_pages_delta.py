import re

for p in ["public/stock-lens.html", "public/order-flow.html"]:
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            c = f.read()
            matches = [m.start() for m in re.finditer(r'delta', c, re.IGNORECASE)]
            print(f"=== {p} ({len(matches)} matches) ===")
            for idx in matches[:6]:
                print(c[max(0, idx-60):min(len(c), idx+140)].replace('\n', ' '))
    except Exception as e:
        print(f"Error {p}: {e}")
