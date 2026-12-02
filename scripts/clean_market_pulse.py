import sys

def main():
    path = 'data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js'
    with open(path, 'r', encoding='utf-8') as f:
        text = f.read()

    # 1. BacktestPanel removal
    idx1 = text.find('const BacktestPanel = () => {')
    idx2 = text.find('const Ga=()=>{', idx1)
    if idx1 != -1 and idx2 != -1:
        print(f"Removing BacktestPanel from {idx1} to {idx2}")
        text = text[:idx1] + text[idx2:]
    else:
        print(f"BacktestPanel indices not found: {idx1}, {idx2}")

    # 2. Tab list
    old_tabs = '["screener","momentum","topMovers","heatmap","rotation","fii-dii","global","backtest"]'
    new_tabs = '["screener","momentum","topMovers","heatmap","rotation","fii-dii","global"]'
    if old_tabs in text:
        text = text.replace(old_tabs, new_tabs, 1)
        print("Updated tabs array.")
    else:
        print("old_tabs not found!")

    # 3. Tab button
    btn_target = ',e.jsxs("button",{onClick:()=>J("backtest"),className:`px-3 sm:px-5 py-2.5 font-medium text-sm transition-colors relative whitespace-nowrap ${b==="backtest"?"text-emerald-400 font-bold border-b-2 border-emerald-400":"text-slate-400 hover:text-white"}`,children:["⚡ Institutional Backtests",b==="backtest"&&e.jsx("div",{className:"absolute bottom-0 left-0 w-full h-0.5 bg-emerald-400"})]})'
    if btn_target in text:
        text = text.replace(btn_target, '', 1)
        print("Removed backtest button.")
    else:
        print("btn_target not found!")

    # 4. Tab renderer
    render_target = ':b==="backtest"?e.jsx(BacktestPanel,{}):b==="fii-dii"?'
    render_replace = ':b==="fii-dii"?'
    if render_target in text:
        text = text.replace(render_target, render_replace, 1)
        print("Removed BacktestPanel renderer.")
    else:
        print("render_target not found!")

    assert 'backtest' not in text.lower(), 'backtest still exists in text!'

    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)

    print("Success! Cleaned MarketPulse-Cul1LJWc.js cleanly.")

if __name__ == '__main__':
    main()
