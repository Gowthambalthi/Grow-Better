with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('api_run_custom_scanner')
while idx != -1:
    print('Occurrence at:', idx)
    print(text[max(0, idx-50):min(len(text), idx+300)])
    idx = text.find('api_run_custom_scanner', idx+1)
