/**
 * research/pipeline/notify.js — Telegram notification for RECORDED OF-1 shadow signals ONLY.
 *
 * OR1 is deliberately NOT delivered here (changed 2026-10-06 on instruction): the phone
 * carries the OF-1 spec, which still has to earn its 40-session checkpoint. The OR1 rows
 * remain on the page and in the journal — they simply do not buzz.
 *
 * Every message is stamped PROVISIONAL — NOT CONFIRMED. The read rule is pre-declared at 40
 * sessions; nothing here may be read as a trade instruction, and the message says so.
 *
 * Reuses the existing common/notifications/telegramService.js (bot + chat id config). It does not
 * touch that file and does not duplicate the token handling.
 *
 * Nothing is sent unless you pass --send. Default is a dry run that prints the exact message.
 *
 *   node research/pipeline/notify.js                 # dry run, latest session
 *   node research/pipeline/notify.js --send          # actually send
 *   node research/pipeline/notify.js --session=2026-10-05
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', '..');
const JOURNAL = path.join(__dirname, 'journal.jsonl');
const TELEGRAM = require(path.join(ROOT, 'common', 'notifications', 'telegramService.js'));
// THE POSITIVE / NEGATIVE LEDGER. Telegram carries the POSITIVE side of the
// ledger and nothing else, and that is checked HERE rather than asserted in a
// comment: if OF-1 is ever measured net-negative the send is refused, not
// quietly delivered anyway.
const LEDGER = require(path.join(ROOT, 'strategy-core', 'strategyLedger.js'));

/** WHICH STRATEGY THIS CHANNEL DELIVERS. One constant, so the gate and the
 *  message cannot disagree about what is being sent. */
const DELIVERED_ID = 'OF01';

const argv = process.argv.slice(2);
const SEND = argv.includes('--send');
const arg = (n, d) => {
  const h = argv.find((a) => a.startsWith(`--${n}=`));
  return h ? h.split('=')[1] : d;
};

function readJournal() {
  if (!fs.existsSync(JOURNAL)) return [];
  return fs.readFileSync(JOURNAL, 'utf8')
    .split('\n').filter(Boolean)
    .map((l) => { try { return JSON.parse(l); } catch (e) { return null; } })
    .filter(Boolean)
    .sort((a, b) => String(a.session).localeCompare(String(b.session)));
}

function sideOf(d) {
  const s = String(d).toUpperCase();
  if (['1', '1.0', 'LONG', 'BUY'].includes(s)) return 'BUY';
  if (['-1', '-1.0', 'SHORT', 'SELL'].includes(s)) return 'SELL';
  return s;
}

function minuteLabel(m) {
  return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
}/**
 * WHICH MECHANISM REACHES THE PHONE.
 *
 * This used to deliver OR1. The instruction is now: the phone carries OF-1
 * (research/shadow/OF1_SHADOW_SPEC.md) and NOTHING ELSE — OR1 stays a record on
 * the page and in the journal, it does not buzz. OF-1 is the spec that has to
 * earn its checkpoint; OR1 has already been read.
 *
 * OF-1 signal detail is appended by daily.py to of1_signals.jsonl. When it is
 * absent or empty for a session the message SAYS SO rather than sending a
 * blank or, worse, falling back to OR1's rows.
 */
function of1TradesFor(session) {
  const p = path.join(__dirname, 'of1_signals.jsonl');
  if (!fs.existsSync(p)) return { trades: [], missing: true };
  const out = [];
  for (const line of fs.readFileSync(p, 'utf8').split('\n')) {
    if (!line.trim()) continue;
    let d;
    try { d = JSON.parse(line); } catch (e) { continue; }
    if (String(d.session) !== String(session)) continue;
    out.push({
      symbol: d.symbol, side: sideOf(d.side), entry: d.entry, exit: d.exit,
      gross: d.gross_bp != null ? d.gross_bp : d.gross,
      net: d.net_bp, reason: d.reason,
    });
  }
  out.sort((a, b) => String(a.entry).localeCompare(String(b.entry)));
  return { trades: out, missing: false };
}

function buildMessage(row, trades, ctx) {
  const o1 = row.of1 || null;
  const lines = [];
  lines.push('PROVISIONAL — NOT CONFIRMED');
  lines.push(`OF-1 shadow signals — ${row.session}`);
  if (ctx.gate) {
    lines.push('LEDGER: ' + (ctx.gate.entry
      ? (ctx.gate.entry.id + ' is ' + ctx.gate.entry.classification.toUpperCase()
         + ' (net PF ' + (ctx.gate.entry.netPF == null ? '—' : ctx.gate.entry.netPF)
         + ', ' + (ctx.gate.entry.trades == null ? '—' : ctx.gate.entry.trades) + ' trades). '
         + 'Telegram carries positive strategies only: ' + (ctx.gate.telegramIds || []).join(', '))
      : ctx.gate.reason));
  }
  if (ctx.missing) {
    lines.push('no OF-1 signal journal recorded for this session');
  } else if (!o1) {
    lines.push('OF-1 not recorded for this session (journal predates the OF-1 block)');
  } else if (!o1.eligible) {
    lines.push(`OF-1 INELIGIBLE — ${o1.reason || 'tape rule not met'} (does not count toward the checkpoint)`);
  } else {
    lines.push(`OF-1 signals: ${o1.signals}   net exp: `
      + (o1.net_exp_bp != null ? o1.net_exp_bp.toFixed(2) + ' bp @7' : '-'));
  }
  lines.push('');
  if (!trades.length) {
    lines.push('no OF-1 signals for this session');
  } else {
    for (const t of trades) {
      const gross = t.gross != null ? Number(t.gross).toFixed(1) : '-';
      const net = t.net != null ? ' net ' + Number(t.net).toFixed(1) : '';
      lines.push(`${t.side} ${t.symbol}  ${t.entry}->${t.exit}  ${gross} bp${net}  (${t.reason || '-'})`);
    }
  }
  lines.push('');
  lines.push('OR1 is intentionally NOT sent — this channel carries OF-1 only.');
  lines.push('READ RULE (frozen): first checkpoint 40 sessions, terminal 80. Not reached.');
  lines.push('Research output only. Do not act on it.');
  return lines.join('\n');
}

/** One message per session, ever. A daily job gets re-run; without this each re-run
 *  is another push, which is how a "daily" notifier becomes hundreds of messages. */
const SENT_STATE = path.join(__dirname, '.notify_sent.json');
function alreadySent(session) {
  try {
    if (!fs.existsSync(SENT_STATE)) return false;
    return !!JSON.parse(fs.readFileSync(SENT_STATE, 'utf8'))[session];
  } catch (e) { return false; }
}
function markSent(session) {
  let st = {};
  try { if (fs.existsSync(SENT_STATE)) st = JSON.parse(fs.readFileSync(SENT_STATE, 'utf8')); } catch (e) { st = {}; }
  st[session] = new Date().toISOString();
  try { fs.writeFileSync(SENT_STATE, JSON.stringify(st, null, 1)); } catch (e) { /* non-fatal */ }
}

async function main() {
  const rows = readJournal();
  if (!rows.length) {
    console.log('[notify] journal empty — nothing recorded, nothing to send.');
    return 0;
  }
  const wanted = arg('session', rows[rows.length - 1].session);
  const row = rows.find((r) => r.session === wanted);
  if (!row) {
    console.error(`[notify] session ${wanted} not in the journal`);
    return 1;
  }
  row.journalCount = rows.length;

  const { trades, missing } = of1TradesFor(wanted);

  // THE GATE. Read the ledger, and refuse to deliver a strategy the ledger does
  // not call positive.
  let gate = { ok: false, reason: 'ledger unavailable' };
  try {
    const led = LEDGER.build();
    const entry = (led.entries || []).find((e) => e.id === DELIVERED_ID);
    gate = entry
      ? { ok: entry.classification === 'positive', entry: entry, telegramIds: led.summary.telegramIds, reason: null }
      : { ok: false, reason: DELIVERED_ID + ' is not in the ledger', telegramIds: led.summary.telegramIds };
  } catch (e) {
    gate = { ok: false, reason: 'the ledger could not be built: ' + e.message };
  }

  const msg = buildMessage(row, trades, { missing: missing, gate: gate });

  console.log('---- message ----');
  console.log(msg);
  console.log('-----------------');

  if (!gate.ok) {
    console.log('[notify] REFUSED — ' + (DELIVERED_ID + ' is not net-POSITIVE in the ledger: ' + (gate.reason || ''))
      + '. Telegram carries positive strategies only. Nothing sent.');
    return 0;
  }

  const cfg = TELEGRAM.loadConfig();
  if (!cfg.enabled) {
    console.log('[notify] notifications disabled in notification_settings.json — not sent.');
    return 0;
  }
  if (!SEND) {
    console.log('[notify] DRY RUN — pass --send to actually deliver.');
    return 0;
  }
  if (!cfg.chatId) {
    console.log('[notify] no chatId configured — run autoDetectChatId() first. Not sent.');
    return 0;
  }
  if (alreadySent(wanted) && !argv.includes('--force')) {
    console.log('[notify] ALREADY SENT for ' + wanted + ' — refusing a duplicate push (--force to override).');
    return 0;
  }
  try {
    await TELEGRAM.sendPhoneNotification(msg, { chatId: cfg.chatId });
    markSent(wanted);
    console.log('[notify] sent.');
  } catch (e) {
    console.error('[notify] send failed:', e.message);
    return 1;
  }
  return 0;
}

main().then((c) => process.exit(c));
