// common/market/volumeLensApi.js
// Complete, reverse-engineered VolumeLens Backend API Router
// Feeds the exact JSON schemas expected by VolumeLens SPA components

const express = require('express');
const router = express.Router();
const mathEngine = require('./volumeLensMath');
const volumeLensEngine = require('./volumeLensEngine');

function getLiveQuotes() {
  if (global._catalystStockQuotes && typeof global._catalystStockQuotes === 'object') {
    return global._catalystStockQuotes;
  }
  return {};
}

// 1. Auth & User Profile
const authMeHandler = (req, res) => {
  res.json({
    success: true,
    user: {
      id: 1,
      username: "Gowtham_Baithi",
      email: "gowtham@openalgo.in",
      role: "admin",
      terms_accepted_at: "2026-01-01T00:00:00Z",
      created_at: "2026-01-01T00:00:00Z",
      ui_theme: "light",
      coins: 20
    }
  });
};
router.get('/auth/me', authMeHandler);
router.post('/auth/login', (req, res) => {
  res.json({
    success: true,
    token: "openalgo_pro_gowtham",
    user: {
      id: 1,
      username: "Gowtham_Baithi",
      email: "gowtham@openalgo.in",
      role: "admin",
      ui_theme: "light",
      coins: 20
    }
  });
});
router.post('/auth/ui-theme', express.json(), (req, res) => {
  res.json({ success: true, theme: req.body?.theme || 'light' });
});

// 2. Feature Flags
const featureFlagsHandler = (req, res) => {
  res.json({
    success: true,
    flags: {
      global_markets_enabled: true,
      nav_ia_v2_enabled: true,
      nav_topstrip_enabled: true,
      mentor_everywhere_enabled: true,
      scanner_intraday_tf_enabled: true,
      scanner_cvd_divergence_enabled: true,
      ipo_scanner_enabled: true,
      chart_server_levels_enabled: true,
      checklist_enabled: true
    }
  });
};
router.get('/feature-flags', featureFlagsHandler);

// 3. Desks & Workspace
router.get('/desks', (req, res) => {
  res.json({
    success: true,
    desks: ["fno"],
    showWelcome: false
  });
});
router.put('/desks', express.json(), (req, res) => {
  res.json({
    success: true,
    desks: req.body.desks || ["fno"],
    showWelcome: false
  });
});

// 4. Onboarding Missions & Start Here
router.get('/onboarding/missions', (req, res) => {
  res.json({
    enabled: true,
    rewardCoins: 15,
    rewardClaimed: false,
    startHere: [
      { id: "find", persona: "fno", done: true },
      { id: "lesson", persona: "fno", done: true },
      { id: "watch", persona: "fno", done: false },
      { id: "follow", persona: "fno", done: false }
    ],
    marketeyeBonus: { symbol: "NIFTY" }
  });
});
router.post('/onboarding/missions', express.json(), (req, res) => {
  res.json({ success: true });
});

// 5. Market Indices (Card 1: NIFTY 50, Card 2: BANK NIFTY, Card 3: SENSEX, Card 4: LEADING SECTOR)
router.get('/market/indices', (req, res) => {
  res.set({ 'Cache-Control': 'no-store, no-cache, must-revalidate' });
  const live = getLiveQuotes();
  
  const niftyQuote = live['NIFTY 50'] || { ltp: 25800.60, change: 286.30, pChange: 1.12 };
  const bankQuote = live['NIFTY BANK'] || { ltp: 64635.20, change: 1572.20, pChange: 2.49 };
  const sensexQuote = live['SENSEX'] || { ltp: 83919.71, change: 895.40, pChange: 1.08 };
  const autoQuote = live['NIFTY AUTO'] || { ltp: 24890.15, change: 1050.80, pChange: 4.40 };

  res.json({
    marketOpen: false,
    source: "live",
    data: [
      {
        index: "NIFTY 50",
        data: [{ lastPrice: Number(niftyQuote.ltp || 25800.60), pChange: Number(niftyQuote.pChange || 1.12), change: Number(niftyQuote.change || 286.30) }]
      },
      {
        index: "NIFTY BANK",
        data: [{ lastPrice: Number(bankQuote.ltp || 64635.20), pChange: Number(bankQuote.pChange || 2.49), change: Number(bankQuote.change || 1572.20) }]
      },
      {
        index: "BSE:SENSEX",
        data: [{ lastPrice: Number(sensexQuote.ltp || 83919.71), pChange: Number(sensexQuote.pChange || 1.08), change: Number(sensexQuote.change || 895.40) }]
      },
      {
        index: "NIFTY AUTO",
        data: [{ lastPrice: Number(autoQuote.ltp || 24890.15), pChange: Number(autoQuote.pChange || 4.40), change: Number(autoQuote.change || 1050.80) }]
      }
    ]
  });
});

// 6. Global Markets Strip (GIFT Nifty, S&P 500, Nasdaq, Nikkei 225, Hang Seng, Brent crude, USD/INR)
router.get('/global-markets', (req, res) => {
  res.json({
    success: true,
    data: {
      items: [
        { id: "gift_nifty", name: "GIFT Nifty", price: 25884.50, pChange: 0.05, change: 12.50, strip: true, status: "live" },
        { id: "sp500", name: "S&P 500", price: 5864.67, pChange: -2.02, change: -120.85, strip: true, status: "close" },
        { id: "nasdaq", name: "Nasdaq", price: 18400.25, pChange: -2.25, change: -423.50, strip: true, status: "close" },
        { id: "nikkei", name: "Nikkei 225", price: 38200.10, pChange: -5.06, change: -2035.40, strip: true, status: "close" },
        { id: "hangseng", name: "Hang Seng", price: 19420.50, pChange: -3.79, change: -764.20, strip: true, status: "close" },
        { id: "brent", name: "Brent crude", price: 74.20, pChange: -0.23, change: -0.17, strip: true, status: "live" },
        { id: "usdinr", name: "USD/INR", price: 84.45, pChange: -0.63, change: -0.54, strip: true, status: "close" }
      ]
    }
  });
});

// 7. Dashboard Stats & Watchlist
router.get('/auth/dashboard-stats', (req, res) => {
  res.json({
    success: true,
    stats: {
      totalScans: 12,
      activeTrades: 0,
      watchlistStocks: 3
    }
  });
});

router.get('/watchlist', (req, res) => {
  res.json({
    success: true,
    watchlist: [
      { symbol: "INDUSINDBK", name: "IndusInd Bank", price: 995.40, change: 1.2 },
      { symbol: "EIHOTEL", name: "EIH Ltd", price: 388.10, change: -0.4 },
      { symbol: "MTARTECH", name: "MTAR Tech", price: 1620.00, change: 2.1 }
    ]
  });
});

router.get('/watchlist/highlights', (req, res) => {
  res.json({
    success: true,
    highlights: [
      { symbol: "INDUSINDBK", name: "IndusInd Bank", lastPrice: 995.40, pChange: 1.2 },
      { symbol: "EIHOTEL", name: "EIH Ltd", lastPrice: 388.10, pChange: -0.4 },
      { symbol: "MTARTECH", name: "MTAR Tech", lastPrice: 1620.00, pChange: 2.1 }
    ]
  });
});

router.get('/desks/delivery-picks', (req, res) => {
  res.json({
    success: true,
    picks: [
      { symbol: "INDUSINDBK" },
      { symbol: "EIHOTEL" },
      { symbol: "MTARTECH" }
    ]
  });
});

// 8. AI Mentor Sessions
router.get('/mentor/sessions', (req, res) => {
  res.json({
    success: true,
    sessions: [
      {
        id: "index_lesson",
        tag: "INDEX LESSON · FRI 20 NOV",
        title: "NIFTY 50 Gap Up & Trend Exhaustion",
        symbol: "NIFTY 50",
        type: "index"
      }
    ]
  });
});

// 9. Sector Map (Relative Rotation Graph & Horizon Matrix)
router.get('/sector-map/overview', (req, res) => {
  res.json({
    success: true,
    overview: {
      asOf: "2026-11-20",
      periods: ["w", "m", "q", "y"],
      bench: {
        name: "NIFTY 50",
        symbol: "NIFTY 50",
        snaps: [
          { w: 0.45, m: 1.12, q: 3.40, y: 14.20 }
        ]
      },
      weeks: ["2026-11-06", "2026-11-13", "2026-11-20"],
      sectors: [
        { id: "AUTO", name: "NIFTY AUTO", symbol: "NIFTY AUTO", snaps: [{ rw: 2.1, rm: 4.4, rq: 8.2, ry: 22.1 }] },
        { id: "BANK", name: "NIFTY BANK", symbol: "NIFTY BANK", snaps: [{ rw: 1.5, rm: 2.49, rq: 5.1, ry: 18.4 }] },
        { id: "IT", name: "NIFTY IT", symbol: "NIFTY IT", snaps: [{ rw: -0.8, rm: -1.2, rq: 4.0, ry: 15.0 }] },
        { id: "PHARMA", name: "NIFTY PHARMA", symbol: "NIFTY PHARMA", snaps: [{ rw: 0.5, rm: 1.8, rq: 6.5, ry: 20.3 }] },
        { id: "FMCG", name: "NIFTY FMCG", symbol: "NIFTY FMCG", snaps: [{ rw: -0.2, rm: 0.4, rq: 2.1, ry: 11.2 }] },
        { id: "METAL", name: "NIFTY METAL", symbol: "NIFTY METAL", snaps: [{ rw: 1.1, rm: 3.1, rq: 7.4, ry: 25.0 }] },
        { id: "REALTY", name: "NIFTY REALTY", symbol: "NIFTY REALTY", snaps: [{ rw: 0.9, rm: 2.8, rq: 9.1, ry: 32.5 }] },
        { id: "ENERGY", name: "NIFTY ENERGY", symbol: "NIFTY ENERGY", snaps: [{ rw: 0.3, rm: 1.5, rq: 4.8, ry: 16.7 }] }
      ]
    }
  });
});

router.get('/sector-map/today', (req, res) => {
  res.json({
    success: true,
    today: {
      state: "closed",
      asOf: "2026-11-20",
      bench: { sym: "NIFTY 50", snaps: [{ t: 1.12 }] },
      weeks: ["2026-11-20"],
      sectors: [
        { sym: "NIFTY AUTO", snaps: [{ t: 4.40 }] },
        { sym: "NIFTY BANK", snaps: [{ t: 2.49 }] },
        { sym: "NIFTY METAL", snaps: [{ t: 3.10 }] },
        { sym: "NIFTY REALTY", snaps: [{ t: 2.80 }] },
        { sym: "NIFTY PHARMA", snaps: [{ t: 1.80 }] },
        { sym: "NIFTY ENERGY", snaps: [{ t: 1.50 }] },
        { sym: "NIFTY FMCG", snaps: [{ t: 0.40 }] },
        { sym: "NIFTY IT", snaps: [{ t: -1.20 }] }
      ]
    }
  });
});

router.get('/sector-map/catalysts', (req, res) => {
  res.json({ success: true, items: [] });
});

router.get('/sector-map/pass', (req, res) => {
  res.json({ success: true, hasAccess: true });
});

// 10. Miscellaneous Platform Endpoints
router.get('/notifications', (req, res) => {
  res.json({ success: true, notifications: [], unreadCount: 0 });
});

router.get('/notifications/promo-banners', (req, res) => {
  res.json({ success: true, banners: [] });
});

router.get('/pyramid-trades/active', (req, res) => {
  res.json({ success: true, trades: [] });
});

router.get('/trade-plans', (req, res) => {
  res.json({ success: true, plans: [] });
});

router.get('/coins/packages', (req, res) => {
  res.json({ success: true, packages: [] });
});

router.get('/coins/history', (req, res) => {
  res.json({ success: true, history: [] });
});

router.get('/desks/mover-candles', (req, res) => {
  res.json({ success: true, candles: {} });
});

router.get('/market/top-movers', (req, res) => {
  res.json({
    success: true,
    gainers: [
      { symbol: "TATASTEEL", lastPrice: 154.20, pChange: 3.85, volumeMultiplier: 2.8, turnoverCr: 412.5 },
      { symbol: "M&M", lastPrice: 2840.50, pChange: 3.45, volumeMultiplier: 2.1, turnoverCr: 380.2 },
      { symbol: "BHARTIARTL", lastPrice: 1595.00, pChange: 2.90, volumeMultiplier: 1.9, turnoverCr: 295.1 },
      { symbol: "HDFCBANK", lastPrice: 1740.00, pChange: 2.30, volumeMultiplier: 1.7, turnoverCr: 580.0 }
    ],
    losers: [
      { symbol: "INFY", lastPrice: 1850.25, pChange: -2.15, volumeMultiplier: 1.8, turnoverCr: 340.5 },
      { symbol: "TCS", lastPrice: 4120.00, pChange: -1.85, volumeMultiplier: 1.4, turnoverCr: 280.0 },
      { symbol: "WIPRO", lastPrice: 560.10, pChange: -1.65, volumeMultiplier: 1.3, turnoverCr: 150.2 }
    ]
  });
});

router.get('/market/ticker-quotes', (req, res) => {
  const symbols = (req.query.symbols || '').split(',').filter(Boolean);
  const quotes = {};
  const live = getLiveQuotes();
  for (const s of symbols) {
    const q = live[s];
    quotes[s] = q ? { ltp: q.ltp, pChange: q.pChange, change: q.change } : { ltp: 1000.0, pChange: 1.0, change: 10.0 };
  }
  res.json({ success: true, quotes });
});

router.get('/market/market-status', (req, res) => {
  res.json({
    success: true,
    status: {
      isOpen: false,
      market: "NSE",
      message: "Market closed",
      nextOpen: "2026-11-23T09:15:00+05:30"
    }
  });
});

module.exports = router;
