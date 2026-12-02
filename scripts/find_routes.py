with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    text = f.read()

for i, line in enumerate(text.splitlines()[:120]):
    if 'api_backtest_presets' in line:
        for j in range(max(0, i-5), min(len(text.splitlines()), i+6)):
            print(f"{j+1}: {text.splitlines()[j]}")
