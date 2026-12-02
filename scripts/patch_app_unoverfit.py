# -*- coding: utf-8 -*-
import sys

def patch_app():
    path = 'public/js/scalping-app.js'
    with open(path, 'r', encoding='utf-8') as f:
        text = f.read()

    # 1. getBiasInfo untradeable & bull/bear
    target1 = """  const isPenny = Boolean(c.isPennyStock || p > 0 && p < 30.0 || p <= 0 || /^\\d+$/.test(c.symbol));
  const isLowVol = Boolean(c.isLowVolume || vol > 0 && vol < 25000);
  const isUntradeable = isPenny || isLowVol || Boolean(c.isUntradeable);"""

    replacement1 = """  const isPenny = Boolean(c.isPennyStock || (p > 0 && p < 20.0) || /^\\d+$/.test(c.symbol));
  const isUntradeable = isPenny;"""

    # 2. isBull and isBear in getBiasInfo
    target2 = """  // 5. Confirmed trade to take (BULL)
  const takeTrade = !isUntradeable && !isStaleYesterday && !isRoutine && !hasAlreadyMoved && !isFalling && (c.takeTrade === true || c.tradeStatus === 'TAKE_TRADE_BUY' || c.tradeStatus === 'TAKE_TRADE') && (bias === 'BULLISH' || pred.includes('BUY'));
  const isBull = takeTrade;

  // 6. Confirmed short trade (BEAR) — Strictly gated: NEVER short an exhausted drop (<= -3.8%) or routine news!
  const isBear = !isUntradeable && !isStaleYesterday && !isRoutine && !hasDownsideExhaustion && (c.takeTrade === true || c.tradeStatus === 'TAKE_TRADE_SHORT' || c.tradeStatus === 'SELL_FADE') && (bias === 'BEARISH' || pred.includes('SELL') || c.tradeStatus === 'TAKE_TRADE_SHORT' || isAuctionBearConfirmed || isFalling);"""

    replacement2 = """  // 5. Confirmed trade to take (BULL)
  const isBull = !isUntradeable && !isStaleYesterday && !isRoutineStrict && (c.takeTrade === true || c.tradeStatus === 'TAKE_TRADE_BUY' || bias === 'BULLISH' || pred.includes('BUY') || effNewsMove >= 0.70 || movePct >= 0.70);

  // 6. Confirmed short trade (BEAR)
  const isBear = !isUntradeable && !isStaleYesterday && !isRoutineStrict && (c.takeTrade === true || c.tradeStatus === 'TAKE_TRADE_SHORT' || bias === 'BEARISH' || pred.includes('SELL') || effNewsMove <= -0.70 || movePct <= -0.70);"""

    # 3. Filter ETF/MF from latestList in TopNewsSquareBox
    target3 = """  const latestList = React.useMemo(() => {
    return [...catalysts].filter(c => {
      const p = Number(c.ltp || c.close || c.effectivePrice || 0);"""

    replacement3 = """  const latestList = React.useMemo(() => {
    return [...catalysts].filter(c => {
      const s = String(c.symbol || '').toUpperCase();
      if (s.endsWith('ETF') || s.endsWith('IETF')) return false;
      if (/mirae\\s+asset|fixed\\s+maturity|mutual\\s+fund|isif\\s+nav|nav\\s+as\\s+on|exchange\\s+traded\\s+fund/i.test((c.title || '') + ' ' + (c.description || ''))) return false;
      const p = Number(c.ltp || c.close || c.effectivePrice || 0);"""

    # 4. News pills in TopNewsSquareBox
    target4 = """    if (isUntradeable) {
      btnLabel = 'Untradeable';
      pillClass = 'watch';
    } else if (isNewspaper) {
      btnLabel = 'Routine (Newspaper)';
      pillClass = 'watch';
    } else if (isBoardMeeting) {
      btnLabel = 'Routine (Board Meeting)';
      pillClass = 'watch';
    } else if (isConcall) {
      btnLabel = 'Routine (Transcript)';
      pillClass = 'watch';
    } else if (isSast) {
      btnLabel = 'Routine (SAST 29)';
      pillClass = 'watch';
    } else if (isBull || c.tradeStatus === 'TAKE_TRADE_BUY' || c.tradeStatus === 'TAKE_TRADE') {
      btnLabel = (isLiveMarket ? (c.actionBtnLabel || `Buy ${conf}%`) : (auc && auc.actionBtnLabel ? auc.actionBtnLabel : `Buy ${conf}%`));
      pillClass = 'buy';
    } else if (isBear || c.tradeStatus === 'TAKE_TRADE_SHORT') {
      btnLabel = (isLiveMarket ? (c.actionBtnLabel || `Sell ${conf}%`) : (auc && auc.actionBtnLabel ? auc.actionBtnLabel : `Sell ${conf}%`));
      pillClass = 'sell';"""

    replacement4 = """    if (isUntradeable) {
      btnLabel = 'Untradeable';
      pillClass = 'watch';
    } else if (isBull || c.tradeStatus === 'TAKE_TRADE_BUY') {
      btnLabel = (isLiveMarket ? (c.actionBtnLabel || `Buy ${conf}%`) : (auc && auc.actionBtnLabel ? auc.actionBtnLabel : `Buy ${conf}%`));
      pillClass = 'buy';
    } else if (isBear || c.tradeStatus === 'TAKE_TRADE_SHORT') {
      btnLabel = (isLiveMarket ? (c.actionBtnLabel || `Sell ${conf}%`) : (auc && auc.actionBtnLabel ? auc.actionBtnLabel : `Sell ${conf}%`));
      pillClass = 'sell';
    } else if (isConcall) {
      if (movePct <= -0.70 || effNewsMove <= -0.25) {
        btnLabel = `Sell ${conf}%`;
        pillClass = 'sell';
      } else if (movePct >= 0.70 || effNewsMove >= 0.25) {
        btnLabel = `Buy ${conf}%`;
        pillClass = 'buy';
      } else {
        btnLabel = 'Routine (Transcript)';
        pillClass = 'watch';
      }
    } else if (isNewspaper) {
      btnLabel = 'Routine (Newspaper)';
      pillClass = 'watch';
    } else if (isBoardMeeting) {
      btnLabel = 'Routine (Board Meeting)';
      pillClass = 'watch';
    } else if (isSast) {
      btnLabel = 'Routine (SAST 29)';
      pillClass = 'watch';"""

    text_norm = text.replace('\r\n', '\n')
    t1_norm = target1.replace('\r\n', '\n')
    t2_norm = target2.replace('\r\n', '\n')
    t3_norm = target3.replace('\r\n', '\n')
    t4_norm = target4.replace('\r\n', '\n')

    c1 = text_norm.count(t1_norm)
    c2 = text_norm.count(t2_norm)
    c3 = text_norm.count(t3_norm)
    c4 = text_norm.count(t4_norm)

    print(f"Match counts: c1={c1}, c2={c2}, c3={c3}, c4={c4}")
    if c1 != 1 or c2 != 1 or c3 != 1 or c4 != 1:
        print("ERROR: Target mismatch in scalping-app.js!")
        sys.exit(1)

    text_norm = text_norm.replace(t1_norm, replacement1.replace('\r\n', '\n'))
    text_norm = text_norm.replace(t2_norm, replacement2.replace('\r\n', '\n'))
    text_norm = text_norm.replace(t3_norm, replacement3.replace('\r\n', '\n'))
    text_norm = text_norm.replace(t4_norm, replacement4.replace('\r\n', '\n'))

    with open(path, 'w', encoding='utf-8') as f:
        f.write(text_norm)
    print("SUCCESS: scalping-app.js patched cleanly!")

if __name__ == '__main__':
    patch_app()
