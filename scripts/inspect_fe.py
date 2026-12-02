with open("data/volumelens_dump/assets/StrategyBuilder-CmGNnUxg.js", "r", encoding="utf-8") as f:
    text = f.read()

idx = text.find("function fe({points:")
print("Around function fe (Payoff graph):")
print(text[idx:idx+1500])
