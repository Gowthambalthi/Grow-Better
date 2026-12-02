txt = open('data/volumelens_dump/assets/Layout-Dg9fB4Sy.js', 'r', encoding='utf-8').read()
idx = 128657
# find the component function enclosing line 128657
fn_start = txt.rfind('function', 0, idx)
print('fn_start:', fn_start)
print(txt[fn_start:fn_start+1500])
