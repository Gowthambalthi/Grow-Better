with open("data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js", "r", encoding="utf-8") as f:
    code = f.read()

idx1 = 30265
print("Snippet 1 ($s):", code[idx1-50:idx1+200])

idx2 = 8594
print("Snippet 2 (ws):", code[idx2-50:idx2+200])
