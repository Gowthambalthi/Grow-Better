with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    text = f.read()

idx_route = text.find('@app.get("/api/chart/{symbol:path}")')
idx_spa = text.find('async def serve_spa(')
print('api_chart at:', idx_route, 'serve_spa at:', idx_spa)
