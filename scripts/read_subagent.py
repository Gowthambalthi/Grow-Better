import json

with open('C:/Users/goutham/.gemini/antigravity/brain/af13db34-dbb6-448d-8dc3-06c0e5de696e/.system_generated/logs/transcript.jsonl', 'r', encoding='utf-8') as f:
    lines = f.readlines()

print('Lines count:', len(lines))
for i in range(max(0, len(lines)-10), len(lines)):
    d = json.loads(lines[i])
    print(f"Step {d.get('step_index')}: type={d.get('type')}")
    if d.get('content'):
        print("  content:", str(d.get('content'))[:300])
    if d.get('thinking'):
        print("  thinking:", str(d.get('thinking'))[:300])
