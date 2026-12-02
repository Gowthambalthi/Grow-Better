txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
target = 'xt={left:{tabs:[{id:"p_wl",type:"watchlist"}],active:"p_wl"},center:{tabs:[{id:"p_ch",type:"chart",symbol:"RELIANCE",timeframe:"5minute",lotSize:0},{id:"p_hm",type:"heatmap"}],active:"p_ch"}'
print("Found target in OrderFlowV2?", target in txt)
if target in txt:
    replacement = 'xt={left:{tabs:[],active:null},center:{tabs:[{id:"p_ch",type:"chart",symbol:"RELIANCE",timeframe:"5minute",lotSize:0},{id:"p_hm",type:"heatmap"}],active:"p_ch"}'
    new_txt = txt.replace(target, replacement)
    open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'w', encoding='utf-8').write(new_txt)
    print("Successfully set DEFAULT_PANELS to focus on the chart!")
