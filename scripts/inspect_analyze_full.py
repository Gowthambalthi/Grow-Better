with open("data/volumelens_dump/assets/StrategyBuilder-CmGNnUxg.js", "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("xe.post(\"/fno/cc/builder/analyze\"")
print("Around analyze post:")
print(text[idx-100:idx+1500])
