with open('data/volumelens_dump/assets/SmartMoney-v3.js', 'r', encoding='utf-8') as f:
    c = f.read()

target = 't.volume&&e.jsxs("div",{className:"flex justify-between",children:[e.jsx("span",{className:"text-slate-400",children:"Volume:"}),e.jsxs("span",{className:"text-white",children:[(t.volume/1e3).toFixed(0),"K"]})]})]}),e.jsxs("div",{className:"grid grid-cols-3 gap-2"'
print('Target in c:', target in c)
