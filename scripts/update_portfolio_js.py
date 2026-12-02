with open('public/js/modules/portfolio.js', 'r', encoding='utf-8') as f:
    text = f.read()

target1 = """function missingVal(why) {
  return `<span class="missing-val" style="color:#94A3B8;font-style:italic;font-weight:400;cursor:help;" title="MISSING · ${why}">missing</span>`;
}"""

replacement1 = """function missingVal(why) {
  return `<span class="missing-val" style="color:#94A3B8;font-style:normal;font-weight:500;cursor:help;" title="${why}">—</span>`;
}"""

assert target1 in text, "Target 1 not found in portfolio.js"
text = text.replace(target1, replacement1)

target2 = """  setPctVal('portSumCagr', c.accountReturnPercent || c.cagr);
  setPl('portSumNetPl', c.overallPL);
  setPl('portSumAccountPl', c.accountPL);"""

replacement2 = """  setPctVal('portSumCagr', c.accountReturnPercent != null ? c.accountReturnPercent : (c.cagr != null ? c.cagr : c.overallPLPercent));
  setPl('portSumNetPl', c.overallPL);
  setPl('portSumAccountPl', c.accountPL != null ? c.accountPL : c.overallPL);"""

assert target2 in text, "Target 2 not found in portfolio.js"
text = text.replace(target2, replacement2)

with open('public/js/modules/portfolio.js', 'w', encoding='utf-8') as f:
    f.write(text)
print('Successfully updated portfolio.js')
