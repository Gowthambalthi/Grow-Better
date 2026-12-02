with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Update isStaleYesterday around line 350
old_stale = """  const isStaleYesterday = Boolean(c.tradeStatus === 'STALE_YESTERDAY' || c.timeAgo && (c.timeAgo.includes('d ago') || c.timeAgo.includes('h ago') && parseInt(c.timeAgo) > 10));"""

new_stale = """  const isMarketOpenNow = (() => {
    const d = new Date(Date.now() + 330 * 60000);
    const day = d.getUTCDay();
    if (day === 0 || day === 6) return false;
    const t = d.getUTCHours() * 100 + d.getUTCMinutes();
    return t >= 915 && t < 1530;
  })();
  const isStaleYesterday = isMarketOpenNow && Boolean(c.tradeStatus === 'STALE_YESTERDAY' || (c.timeAgo && (c.timeAgo.includes('d ago') || (c.timeAgo.includes('h ago') && parseInt(c.timeAgo) > 10))));"""

assert old_stale in text, 'old_stale not found!'
text = text.replace(old_stale, new_stale, 1)
print('Updated isStaleYesterday in scalping-app.js')

# 2. Update isPennyOrLowVolume around line 518
old_penny = """function isPennyOrLowVolume(c) {

  if (!c) return true;

  const p = Number(c.ltp || c.close || c.effectivePrice || c.price || 0);

  const isPenny = Boolean(c.isPennyStock || p > 0 && p < 30.0 || p <= 0 || /^\\d+$/.test(c.symbol));

  if (isPenny) return true;

  const v = Number(c.volume || c.effectiveVolume || 0);

  return Boolean(c.isUntradeable || c.isLowVolume || v > 0 && v < 25000);

}"""

new_penny = """function isPennyOrLowVolume(c) {
  if (!c) return true;
  const p = Number(c.ltp || c.close || c.effectivePrice || c.price || 0);
  const isPenny = Boolean(c.isPennyStock || (p > 0 && p < 20.0) || /^\\d+$/.test(c.symbol));
  if (isPenny) return true;
  const v = Number(c.volume || c.effectiveVolume || 0);
  return Boolean(c.isUntradeable || c.isLowVolume || (v > 0 && v < 5000));
}"""

assert old_penny in text, 'old_penny not found!'
text = text.replace(old_penny, new_penny, 1)
print('Updated isPennyOrLowVolume in scalping-app.js')

# 3. Update top5DisplayList around line 4747
old_top5 = """  const top5DisplayList = useMemo(() => {

    if (boardData.top5Catalysts && boardData.top5Catalysts.length > 0) {

      return boardData.top5Catalysts.slice(0, 5);

    }

    return filteredCatalysts.slice(0, 5);

  }, [boardData.top5Catalysts, filteredCatalysts]);"""

new_top5 = """  const top5DisplayList = useMemo(() => {
    if (boardData.top5Catalysts && boardData.top5Catalysts.length > 0) {
      return boardData.top5Catalysts.slice(0, 5);
    }
    if (catalysts && catalysts.length > 0) {
      return catalysts.slice(0, 5);
    }
    return filteredCatalysts.slice(0, 5);
  }, [boardData.top5Catalysts, catalysts, filteredCatalysts]);"""

assert old_top5 in text, 'old_top5 not found!'
text = text.replace(old_top5, new_top5, 1)
print('Updated top5DisplayList in scalping-app.js')

with open('public/js/scalping-app.js', 'w', encoding='utf-8') as f:
    f.write(text)
print('All scalping-app.js updates successful!')
