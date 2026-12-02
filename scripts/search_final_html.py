with open('public/final.html', 'r', encoding='utf-8') as f:
    text = f.read()

terms = ['Institutional Swing', '3Y Backtest', 'ACTIVE SWING CALLS', 'STRICT CALIBRATION', '2.05 PF', '1.62', '2,509']
for t in terms:
    pos = text.find(t)
    print(f"Term '{t}': found at {pos}")
    if pos != -1:
        print(text[max(0, pos-50):min(len(text), pos+150)])
        print("="*40)
