/**
 * public/js/components/ticker.js
 * Live Market Tickers & Market Status Controller
 */

import { api } from '../core/api.js';
import { rawMoney, pct, plSign } from '../core/formatters.js';

// Core symbols polled every tick — they feed the always-visible topbar ticker
// Core symbols polled every tick — they feed the always-visible topbar ticker
const CORE_SYMBOLS = ['GIFTNIFTY', 'NIFTY', 'SENSEX', 'BANKNIFTY', 'FINNIFTY', 'BANKEX', 'MIDCPNIFTY', 'INDIAVIX', 'NIFTYNXT50'];
// Extra Indian rows (MCX commodities) fetched while the Indices List popover is open
const EXTRA_SYMBOLS = ['GOLD', 'SILVER', 'CRUDEOIL', 'NATURALGAS'];
// Indian indices and commodities shown in the popover
const INDIA_SYMBOLS = [...CORE_SYMBOLS, ...EXTRA_SYMBOLS];

const DISPLAY_NAMES = {
  GIFTNIFTY: 'GIFT Nifty', NIFTY: 'NIFTY', SENSEX: 'SENSEX', BANKNIFTY: 'BANKNIFTY', FINNIFTY: 'FINNIFTY',
  BANKEX: 'BANKEX', MIDCPNIFTY: 'MIDCPNIFTY', INDIAVIX: 'INDIA VIX', NIFTYNXT50: 'NIFTYNXT50',
  GOLD: 'MCX GOLD', SILVER: 'MCX SILVER', CRUDEOIL: 'MCX CRUDE', NATURALGAS: 'MCX NATGAS',
};
const ALL_SYMBOLS = Array.from(new Set([...INDIA_SYMBOLS, ...EXTRA_SYMBOLS]));
const tickerPrices = (function() {
  try {
    const raw = sessionStorage.getItem('openalgo_live_quotes');
    if (raw) {
      const q = JSON.parse(raw);
      const res = {};
      if (q.NIFTY && q.NIFTY.price != null) {
        res.NIFTY = {
          price: q.NIFTY.price,
          change: q.NIFTY.change,
          changePct: q.NIFTY.pChange || q.NIFTY.changePct
        };
      }
      if (q.BANKNIFTY && q.BANKNIFTY.price != null) {
        res.BANKNIFTY = {
          price: q.BANKNIFTY.price,
          change: q.BANKNIFTY.change,
          changePct: q.BANKNIFTY.pChange || q.BANKNIFTY.changePct
        };
      }
      return res;
    }
  } catch (_) {}
  return {};
})();

export function isIndianMarketOpen() {
  const now = new Date();
  const utc = now.getTime() + (now.getTimezoneOffset() * 60000);
  const ist = new Date(utc + (3600000 * 5.5));
  const day = ist.getDay(); // 0 = Sun, 6 = Sat
  if (day === 0 || day === 6) return false;

  const hours = ist.getHours();
  const mins = ist.getMinutes();
  const timeNum = hours * 100 + mins;

  // Indian market hours: 09:15 to 15:30 IST. This used to start at 09:00 to cover the pre-open
  // session, but the pre-open feature was removed — so the ticker no longer calls itself "open"
  // for a quarter of an hour during which no continuous trading exists.
  return timeNum >= 915 && timeNum <= 1530;
}

export function togglePopover(popoverId, buttonId) {
  const popover = document.getElementById(popoverId);
  const btn = document.getElementById(buttonId);
  if (!popover) return;
  const isShown = popover.classList.contains('show');

  document.querySelectorAll('.dropdown-popover:not(#portfolioSettingsPopover)').forEach((p) => p.classList.remove('show'));
  document.querySelectorAll('.topbar-index-pill').forEach((b) => b.classList.remove('active'));
  document.querySelectorAll('.portfolio-settings-btn').forEach((b) => b.classList.remove('active'));

  if (!isShown) {
    popover.classList.add('show');
    if (btn) btn.classList.add('active');
    popoverOpen = true;
    updateTickerData(); // lazy-load MCX quotes on open
  } else {
    popoverOpen = false;
  }
}

let selectedSymbolOverride = null;
let popoverOpen = false; // extra MCX quotes are fetched only while this is true

export function initPopovers() {
  const indexPill = document.getElementById('topbarIndexPill');
  if (indexPill) {
    indexPill.addEventListener('click', (e) => {
      e.stopPropagation();
      togglePopover('watchlistPopover', 'topbarIndexPill');
    });
  }

  const cashPill = document.getElementById('cashCardPill');
  if (cashPill) {
    cashPill.addEventListener('click', (e) => {
      e.stopPropagation();
      togglePopover('cashPopover', 'cashCardPill');
    });
  }

  // Click Watchlist Row to switch active topbar index
  document.querySelectorAll('.watch-row').forEach((row) => {
    row.addEventListener('click', (e) => {
      const sym = row.getAttribute('data-symbol');
      if (sym) {
        selectedSymbolOverride = sym;
        renderTickerUI();
        document.querySelectorAll('.dropdown-popover').forEach((p) => p.classList.remove('show'));
      }
    });
  });

  document.addEventListener('click', (e) => {
    if (!e.target.closest('.popover-wrapper') && !e.target.closest('#portfolioSettingsPopover') && !e.target.closest('#settingsModalBackdrop')) {
      document.querySelectorAll('.dropdown-popover:not(#portfolioSettingsPopover)').forEach((p) => p.classList.remove('show'));
      document.querySelectorAll('.topbar-index-pill').forEach((b) => b.classList.remove('active'));
    }
  });
}

let tickerTimer = null;

export async function startTicker() {
  renderTickerUI();
  await updateTickerData();
  if (!tickerTimer) {
    // The top bar drew its quotes once a second, in every tab and every embedded
    // page at once. Index figures move on the feed's own cadence, so 3 s is
    // enough, and a hidden tab stops polling altogether.
    tickerTimer = setInterval(function () {
      if (document.hidden) return;
      updateTickerData();
    }, 3000);
  }
}

async function updateTickerData() {
  try {
    // Lazy polling: core symbols always (topbar feed); extras only while the popover is open
    // or when the selected topbar symbol is an extra one.
    const wanted = new Set(CORE_SYMBOLS);
    if (popoverOpen) EXTRA_SYMBOLS.forEach((s) => wanted.add(s));
    if (selectedSymbolOverride) wanted.add(selectedSymbolOverride);
    const symbolList = ALL_SYMBOLS.filter((s) => wanted.has(s));
    const watchlist = await api(`/api/instruments/watchlist?symbols=${symbolList.join(',')}`).catch(() => []);
    if (Array.isArray(watchlist)) {
      for (const item of watchlist) {
        if (item && item.quote && item.quote.price != null) {
          if (item.symbol === 'GIFTNIFTY' && Number(item.quote.price) < 10000) continue;
          tickerPrices[item.symbol] = {
            price: item.quote.price,
            prevPrice: item.quote.close,
            change: item.quote.change,
            changePct: item.quote.changePct,
            name: item.name,
            lastUpdated: item.lastUpdated,
            source: item.source,
          };
        }
      }
      try {
        sessionStorage.setItem('openalgo_live_quotes', JSON.stringify(tickerPrices));
      } catch (_) {}
    }
    renderTickerUI();
  } catch (err) {
    console.error('ticker update failed:', err.message);
  }
}

function renderTickerUI() {
  const open = isIndianMarketOpen();
  const defaultSym = 'NIFTY';
  const activeSymbol = selectedSymbolOverride || defaultSym;
  const topData = tickerPrices[activeSymbol] || tickerPrices[defaultSym] || tickerPrices.NIFTY;

  // Header Title & Market Tag Update
  const nameEl = document.getElementById('mainHeaderIndexName');
  const marketTagEl = document.getElementById('popoverMarketTag');
  if (nameEl) {
    nameEl.textContent = DISPLAY_NAMES[activeSymbol] || activeSymbol;
  }
  const liveClockEl = document.getElementById('popoverLiveClock');
  if (liveClockEl) {
    const now = new Date();
    const utc = now.getTime() + (now.getTimezoneOffset() * 60000);
    const ist = new Date(utc + (3600000 * 5.5));
    const timeStr = ist.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true });
    const parts = timeStr.split(' ');
    liveClockEl.textContent = parts[0];
    const ampmEl = document.getElementById('popoverLiveAmPm');
    if (ampmEl && parts[1]) ampmEl.textContent = parts[1].toLowerCase();
  }

  // Update Topbar Ticker Value
  const valEl = document.getElementById('niftyCardValue');
  const subEl = document.getElementById('niftyCardSub');
  const arrowEl = document.getElementById('mainHeaderArrow');
  const triEl = document.getElementById('mainHeaderTriangle');
  const valRow = document.getElementById('mainHeaderValRow');

  if (arrowEl) {
    arrowEl.style.display = 'none';
  }

  if (topData && topData.price != null) {
    const change = topData.change != null ? topData.change : (topData.prevPrice != null ? topData.price - topData.prevPrice : null);
    const changePct = topData.changePct != null ? topData.changePct : (topData.prevPrice != null && change != null ? (change / topData.prevPrice) * 100 : null);
    const chgVal = change != null ? Number(change) : null;
    const isPos = chgVal != null ? chgVal >= 0 : true;

    if (valEl) {
      valEl.textContent = rawMoney(topData.price);
      valEl.style.color = chgVal != null ? (isPos ? '#10B981' : '#D64D4D') : 'var(--text, #1E293B)';
    }
    if (triEl) {
      if (chgVal != null) {
        triEl.style.display = 'inline';
        triEl.textContent = isPos ? '▲' : '▼';
        triEl.style.color = isPos ? '#10B981' : '#D64D4D';
      } else {
        triEl.style.display = 'none';
      }
    }
    if (subEl) {
      if (chgVal != null) {
        const chgStr = Math.abs(chgVal).toFixed(2);
        const pctStr = changePct != null ? Math.abs(changePct).toFixed(2) : '0.00';
        subEl.textContent = isPos ? `+${chgStr} (+${pctStr}%)` : `-${chgStr} (-${pctStr}%)`;
        subEl.style.color = isPos ? '#10B981' : '#D64D4D';
      } else {
        subEl.textContent = '—';
        subEl.style.color = 'var(--text-muted, #64748b)';
      }
    }
    if (valRow) {
      valRow.className = `topbar-index-data ${chgVal != null ? (isPos ? 'positive' : 'negative') : ''}`;
    }
  } else {
    // If not live, strictly show lines (—)
    if (valEl) {
      valEl.textContent = '—';
      valEl.style.color = 'var(--text, #1E293B)';
    }
    if (triEl) {
      triEl.style.display = 'none';
    }
    if (subEl) {
      subEl.textContent = '—';
      subEl.style.color = 'var(--text-muted, #64748b)';
    }
    if (valRow) {
      valRow.className = 'topbar-index-data';
    }
  }

  // Update Side-by-Side BANKNIFTY Ticker Pill if present
  const bankData = tickerPrices.BANKNIFTY;
  const bValEl = document.getElementById('bankCardValue');
  const bSubEl = document.getElementById('bankCardSub');
  const bTriEl = document.getElementById('bankHeaderTriangle');
  const bValRow = document.getElementById('bankHeaderValRow');

  if (bankData && bankData.price != null) {
    const bChange = bankData.change != null ? bankData.change : (bankData.prevPrice != null ? bankData.price - bankData.prevPrice : null);
    const bChangePct = bankData.changePct != null ? bankData.changePct : (bankData.prevPrice != null && bChange != null ? (bChange / bankData.prevPrice) * 100 : null);
    const bChgVal = bChange != null ? Number(bChange) : null;
    const bIsPos = bChgVal != null ? bChgVal >= 0 : true;

    if (bValEl) {
      bValEl.textContent = rawMoney(bankData.price);
      bValEl.style.color = bChgVal != null ? (bIsPos ? '#10B981' : '#D64D4D') : 'var(--text, #1E293B)';
    }
    if (bTriEl) {
      if (bChgVal != null) {
        bTriEl.style.display = 'inline';
        bTriEl.textContent = bIsPos ? '▲' : '▼';
        bTriEl.style.color = bIsPos ? '#10B981' : '#D64D4D';
      } else {
        bTriEl.style.display = 'none';
      }
    }
    if (bSubEl) {
      if (bChgVal != null) {
        const chgStr = Math.abs(bChgVal).toFixed(2);
        const pctStr = bChangePct != null ? Math.abs(bChangePct).toFixed(2) : '0.00';
        bSubEl.textContent = bIsPos ? `+${chgStr} (+${pctStr}%)` : `-${chgStr} (-${pctStr}%)`;
        bSubEl.style.color = bIsPos ? '#10B981' : '#D64D4D';
      } else {
        bSubEl.textContent = '—';
        bSubEl.style.color = 'var(--text-muted, #64748b)';
      }
    }
    if (bValRow) {
      bValRow.className = `topbar-index-data ${bChgVal != null ? (bIsPos ? 'positive' : 'negative') : ''}`;
    }
  } else {
    // If not live, strictly show lines (—)
    if (bValEl) {
      bValEl.textContent = '—';
      bValEl.style.color = 'var(--text, #1E293B)';
    }
    if (bTriEl) {
      bTriEl.style.display = 'none';
    }
    if (bSubEl) {
      bSubEl.textContent = '—';
      bSubEl.style.color = 'var(--text-muted, #64748b)';
    }
    if (bValRow) {
      bValRow.className = 'topbar-index-data';
    }
  }

  // Update Watchlist Popover Rows (India + MCX + world indices)
  for (const sym of ALL_SYMBOLS) {
    const row = document.querySelector(`.watch-row[data-symbol="${sym}"]`);
    if (!row) continue;

    // Highlight active selected row
    if (sym === activeSymbol) {
      row.classList.add('active');
    } else {
      row.classList.remove('active');
    }

    const t = tickerPrices[sym];
    if (!t || t.price == null) continue;
    const priceEl = row.querySelector('.w-price');
    const changeEl = row.querySelector('.w-change');
    const change = t.change != null ? t.change : (t.prevPrice != null ? t.price - t.prevPrice : 0);
    const changePct = t.changePct != null ? t.changePct : (t.prevPrice != null ? (change / t.prevPrice) * 100 : 0);
    const chgVal = Number(change || 0);
    const isPos = chgVal >= 0;

    if (priceEl) {
      priceEl.textContent = rawMoney(t.price);
      priceEl.className = `w-price ${isPos ? 'positive' : 'negative'}`;
    }
    if (changeEl) {
      const signPctStr = isPos ? `+${changePct.toFixed(2)}%` : `${changePct.toFixed(2)}%`;
      const signValStr = isPos ? `+${Math.abs(chgVal).toFixed(2)}` : `-${Math.abs(chgVal).toFixed(2)}`;
      changeEl.textContent = `${isPos ? '▲' : '▼'} ${signValStr} (${signPctStr})`;
      changeEl.className = `w-change ${isPos ? 'positive' : 'negative'}`;
    }
  }
}
