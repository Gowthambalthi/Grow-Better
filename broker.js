/**
 * broker.js
 *
 * new Broker('angelone') / new Broker('groww') expose the same methods.
 *
 * Usage:
 *   require('./config/env');
 *   const Broker = require('./broker');
 *   const angel = new Broker('angelone');
 *   await angel.login();
 *   const holdings = await angel.getHoldings();
 */

const EventEmitter = require('events');

const AngelAuth = require('./angelone/auth');
const AngelHoldings = require('./angelone/holdings');
const { AngelMarketFeed, MODE, EXCHANGE_TYPE } = require('./angelone/marketFeed');
const AngelTrading = require('./angelone/trading');
const AngelGtt = require('./angelone/gtt');
const AngelOrderFeed = require('./angelone/orderFeed');

const GrowwAuth = require('./grow/auth');
const GrowwHoldings = require('./grow/holdings');
const GrowwMarketFeed = require('./grow/marketFeed');
const GrowwTrading = require('./grow/trading');
const GrowwOrderFeed = require('./grow/orderFeed');

class Broker extends EventEmitter {
  constructor(brokerName) {
    super();
    this.brokerName = brokerName; // 'angelone' | 'groww'
    this.session = null;
    this._feeds = [null, null, null]; // 3 simultaneous WebSockets for Angel One (Indices, Options, Universe)
    this._feed = null; // backward compatibility: points to _feeds[0]
    this._orderFeed = null;
    this._holdings = null;
    this._trading = null;
    this._gtt = null;
  }

  async login() {
    if (this.brokerName === 'angelone') {
      const { session } = await AngelAuth.login();
      this.session = session;
      this._holdings = new AngelHoldings(session);
      this._trading = new AngelTrading(session);
      // GTT is the broker-side bracket (OCO: stop + target, one firing cancels the other). Angel
      // One only — Groww exposes no equivalent in these adapters, so a bracket press on Groww is
      // refused up front rather than bought and left unprotected.
      this._gtt = new AngelGtt(session);
    } else if (this.brokerName === 'groww') {
      this.session = await GrowwAuth.login();
      this._holdings = new GrowwHoldings(this.session);
      this._trading = new GrowwTrading(this.session);
    } else {
      throw new Error(`Unsupported broker: ${this.brokerName}`);
    }
    return this.session;
  }

  /**
   * Re-login and swap the live session objects. Broker JWTs expire (Angel
   * returns 403 once they do) — callers relogin and retry instead of
   * failing until the next manual server restart.
   */
  async relogin() {
    return this.login();
  }

  async getHoldings() {
    this._assertLoggedIn();
    return this._holdings.getHoldings();
  }

  async placeOrder(order, brokerOptions) {
    this._assertLoggedIn();
    return this._trading.placeOrder(order, brokerOptions);
  }

  /** Validate-only twin of placeOrder: builds the body and reports blockers without sending it. */
  async preflightOrder(order, brokerOptions) {
    this._assertLoggedIn();
    if (!this._trading || !this._trading.preflightOrder) {
      throw new Error('preflightOrder is not implemented for this broker');
    }
    return this._trading.preflightOrder(order, brokerOptions);
  }

  async modifyOrder(orderId, changes, brokerOptions) {
    this._assertLoggedIn();
    return this._trading.modifyOrder(orderId, changes, brokerOptions);
  }

  async cancelOrder(orderId, brokerOptions) {
    this._assertLoggedIn();
    return this._trading.cancelOrder(orderId, brokerOptions);
  }

  /**
   * The GTT client (Angel One only). Returns null rather than throwing on other brokers, so the
   * bracket route can answer "not available for this broker" instead of failing mid-press with a
   * stack trace and an entry already live.
   */
  getGtt() {
    if (!this.session) throw new Error(`Call ${this.brokerName}.login() before using this method.`);
    return this._gtt || null;
  }

  /**
   * Angel One Multi-WebSocket Live Streaming (supports up to 3 simultaneous connections)
   * Socket 0 (ws_indices_scalp): Core Indices (NIFTY, BANKNIFTY, SENSEX) and fast scalp tape
   * Socket 1 (ws_options_strangle): F&O Derivatives (NSE_FO) Strangle legs & options chain
   * Socket 2 (ws_universe_catalysts): Stock Universe (NSE_CM) & Live News Catalysts
   */
  subscribeLiveAngel(tokenList, { exchangeType = EXCHANGE_TYPE.NSE_CM, mode = MODE.LTP, correlationId = 'sub1', socketIndex = undefined } = {}) {
    this._assertLoggedIn();
    const md = Number(mode);
    if (!Object.values(MODE).includes(md)) {
      throw new TypeError(`mode must be one of ${Object.values(MODE).join('|')} (LTP/QUOTE/SNAP_QUOTE/DEPTH), got ${JSON.stringify(mode)}`);
    }
    const ex = Number(exchangeType);
    if (!Object.values(EXCHANGE_TYPE).includes(ex)) {
      throw new TypeError(`exchangeType must be one of ${Object.values(EXCHANGE_TYPE).join('|')}, got ${JSON.stringify(exchangeType)}`);
    }

    // Determine target socket (0 = Indices, 1 = Options/Derivatives, 2 = Universe/Catalysts)
    let targetIndex = socketIndex;
    if (targetIndex === undefined || targetIndex === null) {
      if (ex === EXCHANGE_TYPE.NSE_FO || (correlationId && correlationId.includes('opt'))) {
        targetIndex = 1; // Dedicated Socket 2 for Options Engine
      } else if (correlationId === 'indices' || correlationId === 'idx_cm' || correlationId === 'idx_bse' || (Array.isArray(tokenList) && tokenList.some(t => ['99926000', '99926009', '99919000'].includes(String(t))))) {
        targetIndex = 0; // Dedicated Socket 1 for Core Indices & Scalp
      } else {
        targetIndex = 2; // Dedicated Socket 3 for Equities Universe & News Catalysts
      }
    }
    targetIndex = Math.min(Math.max(Number(targetIndex) || 0, 0), 2);

    const SOCKET_NAMES = ['ws_indices_scalp', 'ws_options_strangle', 'ws_universe_catalysts'];

    if (!this._feeds[targetIndex]) {
      const feed = new AngelMarketFeed(this.session, { socketName: SOCKET_NAMES[targetIndex] });
      feed.on('tick', (t) => {
        t.socketIndex = targetIndex;
        t.feedName = SOCKET_NAMES[targetIndex];
        this.emit('tick', t);
      });
      feed.on('error', (e) => {
        console.error(`[broker] Angel One market feed [${SOCKET_NAMES[targetIndex]}] note:`, e.message);
      });
      feed.connect();
      this._feeds[targetIndex] = feed;
      if (targetIndex === 0) this._feed = feed;
    }

    const feed = this._feeds[targetIndex];
    // Grouped input (the watch/MCX path) carries its OWN exchangeType per group — validate each
    // one against the same enum; flat input takes the validated top-level one.
    const grouped = Array.isArray(tokenList) && tokenList.length && typeof tokenList[0] === 'object';
    const formatted = grouped
      ? tokenList.map((g) => {
          const gex = Number(g && g.exchangeType);
          if (!Object.values(EXCHANGE_TYPE).includes(gex)) {
            throw new TypeError(`exchangeType must be one of ${Object.values(EXCHANGE_TYPE).join('|')}, got ${JSON.stringify(g && g.exchangeType)}`);
          }
          return { ...g, exchangeType: gex };
        })
      : [{ exchangeType: ex, tokens: tokenList }];

    feed.subscribe(correlationId, md, formatted);
  }

  /**
   * FEED HEALTH, READABLE FROM OUTSIDE — reports health of all 3 WebSockets.
   */
  feedStatus() {
    if (this.brokerName !== 'angelone') {
      if (!this._feed || typeof this._feed.status !== 'function') return null;
      return this._feed.status();
    }
    const SOCKET_NAMES = ['ws_indices_scalp', 'ws_options_strangle', 'ws_universe_catalysts'];
    const active = this._feeds.map((f, i) => f ? { index: i, name: SOCKET_NAMES[i], ...f.status() } : null).filter(Boolean);
    if (!active.length) return null;
    const isAnyConnected = this._feeds.some(f => f && f.status() && f.status().connected);
    const primaryStatus = this._feeds[0] ? this._feeds[0].status() : (active[0] || {});
    return {
      ...primaryStatus,
      connected: isAnyConnected,
      activeSockets: active.length,
      sockets: active,
      totalTicks: this._feeds.reduce((sum, f) => sum + (f && f.status() ? (f.status().ticks || 0) : 0), 0)
    };
  }

  /**
   * REBUILD THE FEED SOCKETS. Recycles all active sockets so any dead/displaced socket recovers.
   */
  recycleFeed(reason) {
    if (this.brokerName !== 'angelone') {
      if (!this._feed || typeof this._feed.recycle !== 'function') return false;
      this._feed.recycle(reason);
      return true;
    }
    let recycledAny = false;
    for (const f of this._feeds) {
      if (f && typeof f.recycle === 'function') {
        f.recycle(reason);
        recycledAny = true;
      }
    }
    return recycledAny;
  }

  /** Groww: subscribeLiveGroww(['NSE_RELIANCE']) */
  subscribeLiveGroww(exchangeSymbols, { intervalMs } = {}) {
    this._assertLoggedIn();
    if (!this._feed) {
      this._feed = new GrowwMarketFeed(this.session, { intervalMs });
      this._feed.on('tick', (t) => this.emit('tick', t));
      this._feed.on('error', (e) => this.emit('error', e));
      this._feed.start();
    }
    this._feed.subscribe(exchangeSymbols);
  }

  stopLiveFeed() {
    if (this.brokerName === 'angelone') {
      for (let i = 0; i < this._feeds.length; i++) {
        if (this._feeds[i]) {
          this._feeds[i].close();
          this._feeds[i] = null;
        }
      }
      this._feed = null;
    } else if (this._feed) {
      this._feed.stop();
      this._feed = null;
    }
  }

  // ---- Live order status updates (fills, rejections, etc.) ----
  // Emits 'orderUpdate' events. Angel One is a genuine push WebSocket;
  // Groww is REST-polled underneath (see grow/orderFeed.js for why) —
  // the event you get is the same shape either way: whatever the broker's
  // own order object looks like, not papered over into a fake unified schema.
  subscribeOrderUpdates(opts = {}) {
    this._assertLoggedIn();
    if (this._orderFeed) return; // already subscribed

    if (this.brokerName === 'angelone') {
      this._orderFeed = new AngelOrderFeed(this.session);
      this._orderFeed.on('orderUpdate', (u) => this.emit('orderUpdate', u));
      this._orderFeed.on('error', (e) => this.emit('error', e));
      this._orderFeed.connect();
    } else {
      this._orderFeed = new GrowwOrderFeed(this.session, opts);
      this._orderFeed.on('orderUpdate', (u) => this.emit('orderUpdate', u));
      this._orderFeed.on('error', (e) => this.emit('error', e));
      this._orderFeed.start();
    }
  }

  stopOrderUpdates() {
    if (this._orderFeed) {
      if (this.brokerName === 'angelone') this._orderFeed.close();
      else this._orderFeed.stop();
      this._orderFeed = null;
    }
  }

  _assertLoggedIn() {
    if (!this.session) throw new Error(`Call ${this.brokerName}.login() before using this method.`);
  }
}

module.exports = Broker;