with open('Server.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# Replace lines 5386-5391
p1 = r"""      const dProbe = new Date\(nowMs \+ 330 \* 60000\);
      const tNum = dProbe\.getUTCHours\(\) \* 100 \+ dProbe\.getUTCMinutes\(\);
      let closeDate = new Date\(dProbe\.getTime\(\)\);
      if \(tNum < 1530\) closeDate\.setUTCDate\(closeDate\.getUTCDate\(\) - 1\);
      while \(closeDate\.getUTCDay\(\) === 0 \|\| closeDate\.getUTCDay\(\) === 6\) closeDate\.setUTCDate\(closeDate\.getUTCDate\(\) - 1\);
      const closeCutoffTs = Date\.UTC\(closeDate\.getUTCFullYear\(\), closeDate\.getUTCMonth\(\), closeDate\.getUTCDate\(\), 10, 0, 0\) - 20 \* 60000; // 15:10 IST \(20-min buffer\)"""

r1 = """      const lastClose = sessionTiming.lastMarketClose();
      const closeCutoffTs = lastClose.instant - 20 * 60000; // 15:10 IST on previous trading session"""

assert re.search(p1, text), 'p1 not found'
text = re.sub(p1, r1, text, count=1)
print('Replaced cleanCatalysts cutoff')

# Replace lines 7509-7515
p2 = r"""    let closeDate = new Date\(dNow\.getTime\(\)\);

    if \(timeNum < 1530\) closeDate\.setUTCDate\(closeDate\.getUTCDate\(\) - 1\);

    while \(closeDate\.getUTCDay\(\) === 0 \|\| closeDate\.getUTCDay\(\) === 6\) closeDate\.setUTCDate\(closeDate\.getUTCDate\(\) - 1\);

    const closeCutoffTs = Date\.UTC\(closeDate\.getUTCFullYear\(\), closeDate\.getUTCMonth\(\), closeDate\.getUTCDate\(\), 10, 0, 0\) - 20 \* 60000; // 15:10 IST \(20-min buffer\)"""

r2 = """    const lastClose = sessionTiming.lastMarketClose();
    const closeCutoffTs = lastClose.instant - 20 * 60000; // 15:10 IST on previous trading session"""

assert re.search(p2, text), 'p2 not found'
text = re.sub(p2, r2, text, count=1)
print('Replaced news/stream cutoff 1')

# Replace lines 7527-7530
p3 = r"""        const closeDate = new Date\(dNow\.getTime\(\)\);
        if \(timeNum < 1530\) closeDate\.setUTCDate\(closeDate\.getUTCDate\(\) - 1\);
        while \(closeDate\.getUTCDay\(\) === 0 \|\| closeDate\.getUTCDay\(\) === 6\) closeDate\.setUTCDate\(closeDate\.getUTCDate\(\) - 1\);
        const closeCutoffTs = Date\.UTC\(closeDate\.getUTCFullYear\(\), closeDate\.getUTCMonth\(\), closeDate\.getUTCDate\(\), 10, 0, 0\) - 20 \* 60000; // 15:10 IST \(20-min buffer\)"""

r3 = """        const lastClose = sessionTiming.lastMarketClose();
        const closeCutoffTs = lastClose.instant - 20 * 60000; // 15:10 IST on previous trading session"""

assert re.search(p3, text), 'p3 not found'
text = re.sub(p3, r3, text, count=1)
print('Replaced news/stream cutoff 2')

with open('Server.js', 'w', encoding='utf-8') as f:
    f.write(text)
print('All Server.js cutoffs updated successfully!')
