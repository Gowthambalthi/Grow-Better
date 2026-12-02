with open("data/volumelens_dump/assets/StrategyBuilder-CmGNnUxg.js", "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find('["payoff","Payoff Graph"]')
print(text[idx:idx+1600])
