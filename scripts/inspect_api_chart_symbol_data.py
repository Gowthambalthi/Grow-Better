with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('def api_chart_symbol_data(')
print(text[idx:idx+2500])
