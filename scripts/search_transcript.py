import json

with open(r'C:\Users\goutham\.gemini\antigravity\brain\60e630c7-bafb-4d61-92c8-2fad85ffbb1b\.system_generated\logs\transcript_full.jsonl', 'r', encoding='utf-8') as f:
    for line_num, line in enumerate(f):
        if 'Institutional Swing Trading Metrics' in line:
            obj = json.loads(line)
            print(f"Line {line_num}: step {obj.get('step_index')}, type {obj.get('type')}")
            content = str(obj.get('content', ''))
            pos = content.find('Institutional Swing Trading Metrics')
            if pos != -1:
                print(content[max(0, pos-100):min(len(content), pos+400)])
            thinking = str(obj.get('thinking', ''))
            pos_t = thinking.find('Institutional Swing Trading Metrics')
            if pos_t != -1:
                print("Thinking:", thinking[max(0, pos_t-100):min(len(thinking), pos_t+400)])
            print('='*50)
