with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

target = 'Et=s=>{if(re)return;Re(null);const v=s.filters.map($=>({...$,id:Date.now()+Math.random()}));x("daily"),Te(s.name),P(v),D(s.logic||"AND"),F({filters:s.filters,logic:s.logic||"AND"}),ae(s.defaultColumns||null),o({sortBy:s.defaultSort?.sortBy||"market_cap_cr",sortDir:s.defaultSort?.sortDir||"DESC"}),V([]),Q([]),ee(0),se(null),_("building")}'
print("Found target?", target in text)
