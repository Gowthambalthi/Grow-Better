import urllib.request, json

url = 'http://localhost:4000/api/sector-map/overview'
req = urllib.request.Request(url)
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode('utf-8'))
    ov = data['overview']
    print('asOf:', ov['asOf'])
    print('bench snap:', ov['bench']['snaps'][-1])
    for s in ov['sectors']:
        last_snap = s['snaps'][-1]
        print(f"{s['id']}: rw={last_snap['rw']}%, rm={last_snap['rm']}%, run={last_snap['run']}")
