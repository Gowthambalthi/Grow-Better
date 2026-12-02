with open("data/volumelens_dump/assets/StrategyBuilder-CmGNnUxg.js", "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find('M==="payoff"&&')
print(text[idx+500:idx+2500])
