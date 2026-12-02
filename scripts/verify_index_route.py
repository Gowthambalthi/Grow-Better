with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    c = f.read()

target = 'r.jsx(d,{path:"smart-money",element:r.jsx(V,{flag:"order_blocks_enabled",redirect:"/dashboard",children:r.jsx(w,{pageName:"Smart Money",children:r.jsx(zo,{})})})}),r.jsx(d,{path:"order-blocks",element:r.jsx(N,{to:"/smart-money",replace:!0})})'
print('target in c:', target in c)
