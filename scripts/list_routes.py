import re

with open("backend_py/server.py", "r", encoding="utf-8") as f:
    content = f.read()

routes = re.findall(r'@(?:app|socket_app)\.(?:get|post|api_route)\(["\']([^"\']+)["\']', content)
print("All routes count:", len(routes))
html_routes = [r for r in routes if not r.startswith("/api/") and not r.startswith("/v1/")]
print("Non-API routes:", html_routes)
