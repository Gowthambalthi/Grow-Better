with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# Look for the main MarketPulse component function
pos = text.find('"Top Movers universe"')
func_start = text.rfind('const MarketPulse', 0, pos)
if func_start == -1:
    func_start = text.rfind('function ', 0, pos)
# Let's search for export default
export_pos = text.rfind('export{', 0)
print("Exports:", text[export_pos:])

# Also find all imported variables from index-BoKXV38K.js
# import{b as I,n as Yt,a as Vt,e as Gt,ai as Kt,aj as Xe,ak as qe,al as Xt,ac as qt,am as Qt,an as Zt,ao as Jt,ap as es,m as Ne,aq as ve,_ as ts}from"./index-BoKXV38K.js"
print("Imported:", "I, Yt, Vt, Gt, Kt, Xe, qe, Xt, qt, Qt, Zt, Jt, es, Ne, ve, ts")
