# scripts/patch_premarket.py
import re

with open('common/news/preMarketCatalysts.js', 'r', encoding='utf-8') as f:
    content = f.read()

# Normalize CRLF
content_norm = content.replace('\r\n', '\n')

old_pattern = """    const isPostCloseFiling = (itemTs >= windowStartInstant);
    let reactionStatus = {};
    if (isPostCloseFiling) {
      reactionStatus = {
        moved: false,
        movePct: 0.00,
        moveText: 'Not Moved Yet (0.00%)',
        moveTag: 'UNPRICED',
        timeText: `Filed ${filingTimeIST} · Post-Market Close`,
        volumeStatus: 'Market Closed · Awaiting 09:08 Pre-Open Surge',
        volumeIncreasing: false,
        summary: '⚡ 100% Unpriced Overnight · Prime Coiled Setup for Tomorrow 09:15 Open'
      };
    } else {
      const postMove = Number(changePct || 0);
      const postVol = Number(q ? q.volume : 0);
      const hasMoved = Math.abs(postMove) >= 0.50;
      const volInc = (q && q.rvol && q.rvol >= 1.5) || false;
      reactionStatus = {
        moved: hasMoved,
        movePct: postMove,
        moveText: hasMoved ? `Moved ${postMove > 0 ? '+' : ''}${postMove.toFixed(2)}% post-news` : 'Flat / Low Reaction (< 0.5%)',
        moveTag: hasMoved ? 'MOVED_POST_NEWS' : 'FLAT',
        timeText: `Filed ${filingTimeIST} · Intraday`,
        volumeStatus: volInc ? `Volume surged ${q.rvol}x (₹${((postVol * (stockPrice || 1)) / 1e7).toFixed(1)} Cr)` : 'Volume quiet / normal',
        volumeIncreasing: volInc,
        summary: hasMoved ? `Post-news reaction confirmed (${postMove > 0 ? '+' : ''}${postMove.toFixed(2)}%)` : 'Low reaction post-news'
      };
    }

    scoredStocks.push(Object.assign({}, it, {
      price: stockPrice,
      volume: q ? q.volume : 0,
      changePct,"""

new_block = """    const filingIst = new Date(itemTs + 330 * 60000);
    const filingTNum = filingIst.getUTCHours() * 100 + filingIst.getUTCMinutes();
    const isMarketOpenNow = (ist.getUTCDay() !== 0 && ist.getUTCDay() !== 6 && nowTimeNum >= 915 && nowTimeNum < 1530);
    const isFilingIntraday = (itemTs >= targetOpenInstant) || (filingTNum >= 915 && filingTNum < 1530 && ist.toISOString().slice(0, 10) === filingIst.toISOString().slice(0, 10));

    const isPostCloseFiling = !isMarketOpenNow && !isFilingIntraday && (nowTimeNum >= 1530 || nowTimeNum < 915);
    let reactionStatus = {};
    if (isPostCloseFiling) {
      reactionStatus = {
        moved: false,
        movePct: 0.00,
        moveText: '0.00% Post-News (Unpriced Overnight)',
        moveTag: 'UNPRICED',
        timeText: `Filed ${filingTimeIST} · Post-Market Close`,
        volumeStatus: 'Market Closed · Awaiting 09:08 Pre-Open Surge',
        volumeIncreasing: false,
        summary: '⚡ 100% Unpriced Overnight · Prime Coiled Setup for Tomorrow 09:15 Open'
      };
    } else {
      const filingTracker = require('./filingPriceTracker');
      const pFiling = filingTracker.recordAndGetFilingPrice(sym, itemTs, stockPrice, q ? q.open : null, q ? q.close : null);
      const postMove = (pFiling > 0 && stockPrice > 0)
        ? +(((stockPrice - pFiling) / pFiling) * 100).toFixed(2)
        : Number(changePct || 0);
      const postVol = Number(q ? q.volume : 0);
      const hasMoved = Math.abs(postMove) >= 0.15;
      const volInc = (q && q.rvol && q.rvol >= 1.5) || false;
      const moveSign = postMove > 0 ? '+' : '';
      reactionStatus = {
        moved: hasMoved,
        movePct: postMove,
        moveText: hasMoved ? `Moved ${moveSign}${postMove.toFixed(2)}% post-news` : `${moveSign}${postMove.toFixed(2)}% Post-News (Runway)`,
        moveTag: hasMoved ? 'MOVED_POST_NEWS' : 'UNMOVED',
        timeText: `Filed ${filingTimeIST} · Intraday`,
        volumeStatus: volInc ? `Volume surged ${q.rvol}x (₹${((postVol * (stockPrice || 1)) / 1e7).toFixed(1)} Cr)` : 'Volume quiet / normal',
        volumeIncreasing: volInc,
        summary: hasMoved ? `Post-news reaction confirmed (${moveSign}${postMove.toFixed(2)}%)` : 'Fresh announcement · Pre-move window'
      };
    }

    scoredStocks.push(Object.assign({}, it, {
      price: stockPrice,
      volume: q ? q.volume : 0,
      changePct,
      postNewsMovePct: reactionStatus.movePct,
      reactionMoveText: reactionStatus.moveText,
      reactionTimeStatus: reactionStatus.timeText,"""

if old_pattern in content_norm:
    content_norm = content_norm.replace(old_pattern, new_block, 1)
    with open('common/news/preMarketCatalysts.js', 'w', encoding='utf-8') as f:
        f.write(content_norm.replace('\n', '\r\n'))
    print('SUCCESS')
else:
    print('PATTERN NOT FOUND')
