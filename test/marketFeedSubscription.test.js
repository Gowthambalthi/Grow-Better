'use strict';

/**
 * test/marketFeedSubscription.test.js — the feed must stay inside Angel's limits.
 *
 * Angel One allows a maximum of 50 tokens per subscribe request and a quota of 1,000 token
 * subscriptions per WebSocket connection. `subscribe()` used to put the entire symbol list
 * into ONE payload — 500 tokens worked by luck, but a 1,000-name universe in a single frame
 * is silently truncated by the server, which looks exactly like a quiet market.
 *
 * These tests pin the frame size, the group/exchangeType preservation, the replay list and
 * the session-quota accounting that the 1,000-symbol universe depends on.
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const { AngelMarketFeed, MODE, EXCHANGE_TYPE } = require('../angelone/marketFeed');

/** A feed that never opens a socket: `_send` is captured instead. */
function offlineFeed() {
  const feed = new AngelMarketFeed({
    jwtToken: 'test-jwt', apiKey: 'test-key', clientCode: 'T0000', feedToken: 'test-feed',
  });
  const frames = [];
  feed._send = (payload) => frames.push(payload);
  return { feed, frames };
}

test('1000 tokens are sent as 20 frames of 50, never as one 1000-token payload', () => {
  const { feed, frames } = offlineFeed();
  const tokens = Array.from({ length: 1000 }, (_, i) => String(1000 + i));
  feed.subscribe('capture', MODE.SNAP_QUOTE, [{ exchangeType: EXCHANGE_TYPE.NSE_CM, tokens }]);

  assert.equal(frames.length, 20, '1,000 tokens at 50 per request is 20 requests');
  for (const f of frames) {
    assert.equal(f.params.tokenList.length, 1, 'one group per payload');
    assert.ok(f.params.tokenList[0].tokens.length <= 50,
      'no request may exceed Angel\'s 50-token limit');
    assert.equal(f.params.tokenList[0].exchangeType, EXCHANGE_TYPE.NSE_CM);
    assert.equal(f.params.mode, MODE.SNAP_QUOTE);
    assert.equal(f.action, 1);
  }
  const sent = frames.reduce((n, f) => n + f.params.tokenList[0].tokens.length, 0);
  assert.equal(sent, 1000, 'every token is sent exactly once');
});

test('the remainder chunk is sent, and the exchange type survives per group', () => {
  const { feed, frames } = offlineFeed();
  // NSE 120 tokens + MCX 7 tokens in the same call.
  feed.subscribe('capture', MODE.QUOTE, [
    { exchangeType: EXCHANGE_TYPE.NSE_CM, tokens: Array.from({ length: 120 }, (_, i) => String(i)) },
    { exchangeType: EXCHANGE_TYPE.MCX_FO, tokens: ['111', '222', '333', '444', '555', '666', '777'] },
  ]);

  const sizes = frames.map((f) => f.params.tokenList[0].tokens.length);
  assert.deepEqual(sizes, [50, 50, 20, 7], 'exact frame sizes, remainder included');
  const mcx = frames.filter((f) => f.params.tokenList[0].exchangeType === EXCHANGE_TYPE.MCX_FO);
  assert.equal(mcx.length, 1, 'the small group is its own frame, same call');
  assert.equal(mcx[0].params.tokenList[0].tokens[6], '777', 'order is preserved');
});

test('every emitted frame is registered for replay after a reconnect', () => {
  const { feed, frames } = offlineFeed();
  feed.subscribe('capture', MODE.SNAP_QUOTE, [
    { exchangeType: EXCHANGE_TYPE.NSE_CM, tokens: Array.from({ length: 130 }, (_, i) => String(i)) },
  ]);
  assert.equal(feed.pendingSubscriptions.length, frames.length,
    'a dropped socket must replay the same 3 frames, not one 130-token frame');
  const replayed = feed.pendingSubscriptions.reduce((n, s) => n + s.params.tokenList[0].tokens.length, 0);
  assert.equal(replayed, 130);
});

test('the session quota counts DISTINCT tokens and is exposed on the status', () => {
  const { feed } = offlineFeed();
  feed.subscribe('capture', MODE.SNAP_QUOTE, [{ exchangeType: EXCHANGE_TYPE.NSE_CM, tokens: ['1', '2', '3'] }]);
  feed.subscribe('index', MODE.SNAP_QUOTE, [{ exchangeType: EXCHANGE_TYPE.NSE_CM, tokens: ['99926000', '99926009'] }]);
  // Re-subscribing the same token must not inflate the count.
  feed.subscribe('capture', MODE.SNAP_QUOTE, [{ exchangeType: EXCHANGE_TYPE.NSE_CM, tokens: ['3'] }]);

  const status = feed.status();
  assert.equal(status.subscribedTokens, 5, '3 capture + 2 index, duplicates not double-counted');
  assert.equal(status.tokenQuota, 1000);
});
