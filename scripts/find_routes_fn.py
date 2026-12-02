txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = 107796
# find the component function that defines the routes
fn_start = txt.rfind('function', 0, idx)
print('fn_start:', fn_start)
print(txt[fn_start:fn_start+1000])
