with open('backend_py/engine/orderflow_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('clv = (c_close - c_low) / span')
print(text[idx-50:idx+1500])
