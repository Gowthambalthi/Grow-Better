import re

def dissect_sector_map():
    with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
        js = f.read()

    print("--- SECTOR MAP DISSECTION ---")
    # Search around /sector-map/overview
    idx = js.find('/sector-map/overview')
    if idx != -1:
        print("Surrounding code for /sector-map/overview:")
        print(js[max(0, idx - 200): min(len(js), idx + 800)])

    # Search around /sector-map/today
    idx2 = js.find('/sector-map/today')
    if idx2 != -1:
        print("\nSurrounding code for /sector-map/today:")
        print(js[max(0, idx2 - 200): min(len(js), idx2 + 800)])

    # Search for canvas or scatter or bubble chart rendering
    for match in re.finditer(r'(quadrant|Leading|Improving|Weakening|Lagging|canvas|rotation|bubbles|trail)', js, re.IGNORECASE):
        start = max(0, match.start() - 50)
        end = min(len(js), match.end() + 100)
        # print sample
        # print("Match:", match.group(0), "->", js[start:end])

def dissect_money_flow():
    with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
        js = f.read()

    print("\n--- MONEY FLOW DISSECTION ---")
    # Search around /money-flow/board
    idx = js.find('/money-flow/board')
    if idx != -1:
        print("Surrounding code for /money-flow/board:")
        print(js[max(0, idx - 200): min(len(js), idx + 800)])

    # Search around /money-flow/stocks
    idx2 = js.find('/money-flow/stocks')
    if idx2 != -1:
        print("\nSurrounding code for /money-flow/stocks:")
        print(js[max(0, idx2 - 200): min(len(js), idx2 + 800)])

dissect_sector_map()
dissect_money_flow()
