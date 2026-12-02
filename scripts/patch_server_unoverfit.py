# -*- coding: utf-8 -*-
import sys

def patch_server():
    path = 'Server.js'
    with open(path, 'r', encoding='utf-8') as f:
        text = f.read()

    # 1. Penny stock and untradeable definition in Server.js
    target1 = """      const isMutualFundOrEtf = /mirae\\s+asset|fixed\\s+maturity|mutual\\s+fund|growth\\s+fund|debt\\s+fund|index\\s+fund/i.test((c.title || '') + ' ' + (c.description || ''));
      const isPennyStock = (effectivePrice > 0 && effectivePrice < 30.0) || effectivePrice <= 0 || isNumericTicker || isMutualFundOrEtf;

      const isLowVolume = effectiveVolume < 25000;

      const isDeadVolume = effectiveVolume <= 100;

      const isUntradeable = isPennyStock || isLowVolume || isDeadVolume;"""

    replacement1 = """      const isMutualFundOrEtf = /mirae\\s+asset|fixed\\s+maturity|mutual\\s+fund|growth\\s+fund|debt\\s+fund|index\\s+fund|isif\\s+nav|nav\\s+as\\s+on|exchange\\s+traded\\s+fund/i.test((c.title || '') + ' ' + (c.description || '')) || sym.endsWith('ETF') || sym.endsWith('IETF');
      const isPennyStock = (effectivePrice > 0 && effectivePrice < 20.0) || effectivePrice <= 0 || isNumericTicker || isMutualFundOrEtf;

      const isLowVolume = effectiveVolume > 0 && effectiveVolume < 5000;

      const isDeadVolume = effectiveVolume > 0 && effectiveVolume <= 50;

      const isUntradeable = isPennyStock; // Do not falsely mark liquid stocks untradeable just because volume is not yet synced!"""

    # 2. Filter out ETF/MF from allFilingsStrictDesc in Server.js
    target2 = """    const allFilingsStrictDesc = [...cleanCatalysts].sort((a, b) => {"""

    replacement2 = """    const allFilingsStrictDesc = [...cleanCatalysts].filter(c => {
      const s = String(c.symbol || '').toUpperCase();
      if (s.endsWith('ETF') || s.endsWith('IETF')) return false;
      if (/mirae\\s+asset|fixed\\s+maturity|mutual\\s+fund|isif\\s+nav|nav\\s+as\\s+on|exchange\\s+traded\\s+fund/i.test((c.title || '') + ' ' + (c.description || ''))) return false;
      return true;
    }).sort((a, b) => {"""

    text_norm = text.replace('\r\n', '\n')
    t1_norm = target1.replace('\r\n', '\n')
    t2_norm = target2.replace('\r\n', '\n')

    c1 = text_norm.count(t1_norm)
    c2 = text_norm.count(t2_norm)

    print(f"Match counts: c1={c1}, c2={c2}")
    if c1 != 1 or c2 != 1:
        print("ERROR: Target mismatch in Server.js!")
        sys.exit(1)

    text_norm = text_norm.replace(t1_norm, replacement1.replace('\r\n', '\n'))
    text_norm = text_norm.replace(t2_norm, replacement2.replace('\r\n', '\n'))

    with open(path, 'w', encoding='utf-8') as f:
        f.write(text_norm)
    print("SUCCESS: Server.js un-overfitted cleanly!")

if __name__ == '__main__':
    patch_server()
