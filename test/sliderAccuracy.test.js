const test = require('node:test');
const assert = require('node:assert/strict');

function calcSlider(c) {
  const isShort = String(c.action || c.side || 'BUY').toUpperCase().includes('SELL') || String(c.action || c.side || 'BUY').toUpperCase().includes('SHORT');
  const entry = Number(c.entryPrice || c.fillPrice || c.limitEntry || 0);
  const sl = Number(c.stopLoss || c.stop || 0);
  const target = Number(c.target1 || c.target || 0);
  const ltp = Number(c.ltp || entry || 0);

  let entryPos = 50;
  let ltpPos = 50;
  if (isShort) {
    if (sl > target && target > 0) {
      const totalRange = sl - target;
      entryPos = Math.max(6, Math.min(94, ((sl - entry) / totalRange) * 100));
      ltpPos = Math.max(0, Math.min(100, ((sl - ltp) / totalRange) * 100));
    }
  } else {
    if (target > sl && sl > 0) {
      const totalRange = target - sl;
      entryPos = Math.max(6, Math.min(94, ((entry - sl) / totalRange) * 100));
      ltpPos = Math.max(0, Math.min(100, ((ltp - sl) / totalRange) * 100));
    }
  }

  const outKey = String(c.outcomeKey || c.exitReason || c.status || '').toUpperCase();
  const verdStr = String(c.verdict || '').toUpperCase();
  if (outKey === 'STOP_LOSS_HIT' || outKey === 'LOST' || verdStr.includes('STOP LOSS')) {
    ltpPos = 0;
  } else if (outKey === 'TARGET_HIT' || outKey === 'WON' || verdStr.includes('TARGET')) {
    ltpPos = 100;
  } else if (outKey === 'CANCELLED') {
    ltpPos = entryPos;
  }

  const inProfit = ltpPos >= entryPos;
  const fillColor = inProfit ? '#10b981' : '#ef4444';
  const fillLeft = Math.min(entryPos, ltpPos);
  const fillWidth = Math.abs(ltpPos - entryPos);

  return { entryPos, ltpPos, inProfit, fillColor, fillLeft, fillWidth };
}

test('Long trade in profit: Green fill towards Target', () => {
  const res = calcSlider({ action: 'BUY', entryPrice: 100, stopLoss: 90, target1: 120, ltp: 110 });
  assert.equal(res.inProfit, true);
  assert.equal(res.fillColor, '#10b981');
  assert.ok(res.ltpPos > res.entryPos);
  assert.equal(res.fillLeft.toFixed(1), '33.3');
  assert.equal(res.fillWidth.toFixed(1), '33.3');
});

test('Long trade in loss: Red fill towards SL', () => {
  const res = calcSlider({ action: 'BUY', entryPrice: 100, stopLoss: 90, target1: 120, ltp: 95 });
  assert.equal(res.inProfit, false);
  assert.equal(res.fillColor, '#ef4444');
  assert.ok(res.ltpPos < res.entryPos);
  assert.equal(res.fillLeft.toFixed(1), '16.7');
  assert.equal(res.fillWidth.toFixed(1), '16.7');
});

test('Long trade stopped out: Dot at 0%, Red fill from 0 to Entry', () => {
  const res = calcSlider({ action: 'BUY', entryPrice: 100, stopLoss: 90, target1: 120, ltp: 89, outcomeKey: 'STOP_LOSS_HIT' });
  assert.equal(res.ltpPos, 0);
  assert.equal(res.inProfit, false);
  assert.equal(res.fillColor, '#ef4444');
  assert.equal(res.fillLeft, 0);
  assert.equal(res.fillWidth.toFixed(1), '33.3');
});

test('Short trade in profit: Green fill towards Target', () => {
  const res = calcSlider({ action: 'SELL', entryPrice: 100, stopLoss: 110, target1: 80, ltp: 90 });
  assert.equal(res.inProfit, true);
  assert.equal(res.fillColor, '#10b981');
  assert.ok(res.ltpPos > res.entryPos);
  assert.equal(res.fillLeft.toFixed(1), '33.3');
  assert.equal(res.fillWidth.toFixed(1), '33.3');
});

test('Short trade in loss: Red fill towards SL', () => {
  const res = calcSlider({ action: 'SELL', entryPrice: 100, stopLoss: 110, target1: 80, ltp: 105 });
  assert.equal(res.inProfit, false);
  assert.equal(res.fillColor, '#ef4444');
  assert.ok(res.ltpPos < res.entryPos);
  assert.equal(res.fillLeft.toFixed(1), '16.7');
  assert.equal(res.fillWidth.toFixed(1), '16.7');
});

test('CPPLUS Stop Loss Hit (user screenshot case): Dot at 0%, Red fill from 0 to Entry', () => {
  const res = calcSlider({
    action: 'SELL',
    entryPrice: 3878.50,
    stopLoss: 3879.21,
    target1: 3873.30,
    ltp: 3879.70,
    outcomeKey: 'STOP_LOSS_HIT',
    status: 'LOST'
  });
  assert.equal(res.ltpPos, 0, 'LTP dot must be pinned at 0% (SL) when STOP_LOSS_HIT');
  assert.equal(res.inProfit, false);
  assert.equal(res.fillColor, '#ef4444', 'Fill color must be Red for loss');
  assert.equal(res.fillLeft, 0, 'Fill left must start at 0%');
  assert.equal(res.entryPos.toFixed(1), '12.0');
  assert.equal(res.fillWidth.toFixed(1), '12.0');
});

test('Target Hit: Dot at 100%, Green fill from Entry to 100%', () => {
  const res = calcSlider({
    action: 'SELL',
    entryPrice: 3878.50,
    stopLoss: 3879.21,
    target1: 3873.30,
    ltp: 3873.00,
    outcomeKey: 'TARGET_HIT',
    status: 'WON'
  });
  assert.equal(res.ltpPos, 100, 'LTP dot must be at 100% (Target)');
  assert.equal(res.inProfit, true);
  assert.equal(res.fillColor, '#10b981');
  assert.equal(res.fillLeft.toFixed(1), '12.0');
  assert.equal(res.fillWidth.toFixed(1), '88.0');
});
