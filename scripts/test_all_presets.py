import re
import json
import requests

with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx_oe = text.find('Oe=[')
idx_oe_end = text.find('];', idx_oe)
oe_text = text[idx_oe+3:idx_oe_end+1]

# Extract presets with id, name, logic, filters
# We can parse them using regex
preset_blocks = re.findall(r'\{id:"([^"]+)",name:"([^"]+)",description:"([^"]+)",icon:"[^"]*",color:"[^"]*",category:"[^"]*"(?:,popular:!0)?,filters:\[(.*?)\](?:,logic:"([^"]*)")?', oe_text)

print(f"Found {len(preset_blocks)} presets.")

for pid, pname, pdesc, pfilters, plogic in preset_blocks:
    logic = plogic if plogic else "AND"
    # parse filters
    filter_objs = []
    for fmatch in re.finditer(r'\{type:"([^"]+)",operator:"([^"]+)",value:([^}]+)\}', pfilters):
        ftype = fmatch.group(1)
        fop = fmatch.group(2)
        fval_str = fmatch.group(3)
        # cleanup value
        if fval_str.startswith('"') and fval_str.endswith('"'):
            fval = fval_str[1:-1]
        elif fval_str == '!0' or fval_str == 'true':
            fval = True
        elif fval_str == '!1' or fval_str == 'false':
            fval = False
        elif fval_str.startswith('{'):
            # dict like {min:0,max:35
            fval = {"min": 0, "max": 35} if "35" in fval_str else {"min": 70, "max": 100}
        else:
            try:
                fval = float(fval_str)
            except:
                fval = fval_str
        filter_objs.append({"type": ftype, "operator": fop, "value": fval})
    
    payload = {
        "filters": filter_objs,
        "logic": logic,
        "page": 1,
        "pageSize": 50
    }
    try:
        res = requests.post("http://localhost:4000/custom-scanner/run", json=payload, timeout=5)
        data = res.json()
        count = data.get("total", 0)
        print(f"[{pid}] '{pname}' ({logic}): {count} matches")
    except Exception as e:
        print(f"[{pid}] ERROR: {e}")
