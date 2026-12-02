import json

with open('C:/Users/goutham/.gemini/antigravity/brain/07037ee3-f921-4ec3-a21a-7d93dedf0312/.system_generated/logs/transcript.jsonl', 'r', encoding='utf-8') as f:
    lines = [line.strip() for line in f if line.strip()]

print(f"Total steps: {len(lines)}")
for idx in range(max(0, len(lines) - 5), len(lines)):
    data = json.loads(lines[idx])
    print(f"\n--- Step {idx} (source={data.get('source')}, type={data.get('type')}) ---")
    if 'content' in data and data['content']:
        print(data['content'][:500])
    if 'tool_calls' in data:
        print("Tool calls:", [tc.get('name') or tc.get('function', {}).get('name') for tc in data['tool_calls']])
