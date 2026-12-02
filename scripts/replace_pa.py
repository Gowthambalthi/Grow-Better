txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
target = 'Pa=()=>{const{flags:e,loaded:t}=ae(),{isAdmin:n}=Z(),[o,a]=l.useState(()=>typeof window<"u"?pe(window.innerWidth):!1);return l.useEffect(()=>{const i=()=>a(pe(window.innerWidth));return window.addEventListener("resize",i),()=>window.removeEventListener("resize",i)},[]),t?(e.order_flow_v2_enabled===!0||n&&n())&&!o?r.jsx(Ht,{}):r.jsx(Gt,{}):r.jsx("div",{className:"min-h-screen bg-primary flex items-center justify-center text-white",children:"Loading..."})}'
print("Found target?", target in txt)
if target in txt:
    new_txt = txt.replace(target, 'Pa=Ea')
    open('data/volumelens_dump/assets/index-BoKXV38K.js', 'w', encoding='utf-8').write(new_txt)
    print("Successfully replaced Pa with Ea in index-BoKXV38K.js!")
