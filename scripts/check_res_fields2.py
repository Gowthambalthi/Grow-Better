with open('backend_py/engine/full_app_endpoints.py', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('def api_run_custom_scanner')
idx_res = text.find('results.append', idx)
print(text[idx_res+600:idx_res+2200])
