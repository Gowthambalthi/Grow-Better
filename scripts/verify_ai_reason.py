with open('data/volumelens_dump/assets/SmartMoney-v3.js', 'r', encoding='utf-8') as f:
    c = f.read()

target = 't.ai_reason&&e.jsx("p",{className:"text-[10px] text-slate-500 italic mt-0.5 leading-tight",children:t.ai_reason})'
print('target in c:', target in c)
print('occurrences:', c.count(target))
