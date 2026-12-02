import urllib.request, time

req = urllib.request.Request("http://localhost:4000/api/scalping/stream")
res = urllib.request.urlopen(req)

start = time.time()
print("Listening to /api/scalping/stream SSE...")
count = 0
for line in res:
    line_str = line.decode("utf-8").strip()
    if line_str.startswith("event:") or line_str.startswith("data:"):
        print(line_str[:120])
        count += 1
    if count >= 15 or time.time() - start > 4:
        break
