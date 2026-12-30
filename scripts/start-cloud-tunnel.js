/**
 * scripts/start-cloud-tunnel.js
 *
 * Creates a free public HTTPS tunnel to your local 24/7 trading server.
 * Uses Pinggy free SSH tunnel (no account, no credit card).
 * Free Pinggy sessions last 60 minutes, so this script recycles the tunnel
 * every 55 minutes and sends the fresh live URL to Telegram.
 *
 * - Writes the current public URL to logs/live-cloud-url.txt.
 * - Watchdog checks the public URL every 45 seconds; recycles on failure.
 * - Keeps Windows awake with scripts/keep-awake.ps1.
 */
const { spawn, exec, spawnSync } = require('child_process');
const path = require('path');
const fs = require('fs');
const https = require('https');

const ROOT = path.join(__dirname, '..');
try { require('dotenv').config({ path: path.join(ROOT, '.env') }); } catch (_) {}
const LOG_FILE = path.join(ROOT, 'logs', 'live-cloud-url.txt');
// The engine always listens on 4000. Ignore inherited PORT env values (some
// terminals/apps set PORT to their own internal port).
const TARGET_PORT = 4000;
// Renew every 45 minutes. The old session stays valid for 60 minutes, so the
// old link keeps working while the new link is built and deployed to Cloudflare.
const RECYCLE_MS = 45 * 60 * 1000;
const SSH_ARGS = [
  '-o', 'StrictHostKeyChecking=no',
  '-o', 'UserKnownHostsFile=/dev/null',
  '-o', 'ConnectTimeout=15',
  '-o', 'ServerAliveInterval=15',
  '-o', 'ServerAliveCountMax=3',
  '-p', '443',
  '-R0:127.0.0.1:' + TARGET_PORT,
  'a.pinggy.io',
];

if (!fs.existsSync(path.join(ROOT, 'logs'))) {
  fs.mkdirSync(path.join(ROOT, 'logs'), { recursive: true });
}

// 1. Keep-Awake Guard on Windows
let keepAwakeProc = null;
if (process.platform === 'win32') {
  const keepAwakeScript = path.join(__dirname, 'keep-awake.ps1');
  if (fs.existsSync(keepAwakeScript)) {
    try {
      keepAwakeProc = spawn('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', keepAwakeScript], {
        windowsHide: true,
        stdio: 'ignore'
      });
      console.log('Keep-Awake guard active (system stays awake 24/7 with lid closed).');
    } catch (_) {}
  }

  exec('powershell -NoProfile -Command "(Get-CimInstance Win32_Battery).EstimatedChargeRemaining"', (err, stdout) => {
    if (!err && stdout) {
      const pct = parseInt(stdout.trim(), 10);
      if (pct <= 20) {
        console.log(`BATTERY WARNING: Laptop battery is at ${pct}%. Keep charger plugged in for 24/7 uptime!`);
      }
    }
  });
}

console.log('=================================================================');
console.log(`Initializing 24/7 Free Tunnel (Pinggy) -> http://localhost:${TARGET_PORT}...`);
console.log('=================================================================');

let tunnelProc = null;
let shuttingDown = false;
let currentUrl = null;
let watchdogTimer = null;
let recycleTimer = null;
let failureCount = 0;
let retryDelay = 15000;
let lastErrorAlertAt = 0;

function notifyTelegram(url) {
  try {
    const { sendPhoneNotification } = require('../common/notifications/telegramService');
    const msg = `<b>Grow Better 24/7 Terminal Live</b>\n\n` +
      `<b>Dashboard:</b> ${url}\n` +
      `<b>Engine:</b> Port ${TARGET_PORT}\n\n` +
      `<i>You can safely close your laptop lid. The server is online 24/7.</i>`;
    sendPhoneNotification(msg).catch(() => {});
  } catch (_) {}
}

function notifyTelegramError(title, detail) {
  const now = Date.now();
  if (now - lastErrorAlertAt < 120000) return;
  lastErrorAlertAt = now;
  try {
    const { sendPhoneNotification } = require('../common/notifications/telegramService');
    const msg = `<b>Grow Better cloud tunnel error</b>\n\n` +
      `<b>${title}</b>\n${detail}\n\n` +
      `<i>Time: ${new Date().toLocaleString()}</i>`;
    sendPhoneNotification(msg, { dedupeKey: `tunnel-error:${title}:${Math.floor(now / 600000)}` }).catch(() => {});
  } catch (_) {}
}

function publishLiveLink(baseUrl) {
  try {
    const file = path.join(ROOT, 'public', 'live-link.json');
    const body = JSON.stringify({ base: baseUrl, updatedAt: new Date().toISOString() }, null, 2) + '\n';
    if (fs.existsSync(file) && fs.readFileSync(file, 'utf8') === body) return;
    fs.writeFileSync(file, body, 'utf8');
    const git = (args) => spawnSync('git', args, {
      cwd: ROOT,
      encoding: 'utf8',
      env: Object.assign({}, process.env, { GIT_TERMINAL_PROMPT: '0' }),
    });
    git(['add', 'public/live-link.json']);
    const commit = git(['commit', '-m', `chore(live): publish live tunnel URL ${new Date().toISOString()}`]);
    if (commit.status === 0) {
      const push = git(['push', 'origin', 'main']);
      console.log(push.status === 0
        ? 'Published live tunnel URL to GitHub for the Cloudflare page.'
        : 'Could not push live tunnel URL to GitHub.');
    }
  } catch (e) {
    console.log(`Publish live link failed: ${e.message}`);
  }
}

function handleTunnelOutput(text) {
  const clean = text.replace(/\x1b\[[0-9;]*m/g, '');
  if (!currentUrl) {
    const match = clean.match(/https:\/\/[a-z0-9.-]+\.pinggy-free\.link/i) ||
      clean.match(/https:\/\/[a-z0-9.-]+\.free\.pinggy\.net/i);
    if (match) {
      currentUrl = match[0];
      const liveLink = `${currentUrl}/live.html`;
      retryDelay = 15000;
      try { fs.writeFileSync(LOG_FILE, currentUrl, 'utf8'); } catch (_) {}
      publishLiveLink(currentUrl);

      console.log('\n=================================================================');
      console.log('YOUR LIVE CLOUD TRADING URL IS READY!');
      console.log('=================================================================');
      console.log(`PUBLIC LIVE LINK:  ${liveLink}`);
      console.log(`LOCAL BROWSER URL: http://localhost:${TARGET_PORT}`);
      console.log('=================================================================');
      console.log('Open the live link in any browser. If Pinggy shows a Caution page, click Enter site once.');
      console.log('The link opens the strategy-history dashboard. Pinggy link lasts 60 minutes; this script renews it every 45 minutes.');
      console.log('=================================================================\n');

      notifyTelegram(liveLink);
      startWatchdog();
      startRecycleTimer();
    }
  }
}

function startRecycleTimer() {
  if (recycleTimer) clearTimeout(recycleTimer);
  recycleTimer = setTimeout(() => {
    if (shuttingDown) return;
    console.log(`[${new Date().toLocaleTimeString()}] Recycling tunnel before Pinggy free 60-minute expiry...`);
    if (tunnelProc) {
      try { tunnelProc.kill(); } catch (_) {}
    }
  }, RECYCLE_MS);
}

function startTunnel() {
  if (shuttingDown) return;

  if (recycleTimer) {
    clearTimeout(recycleTimer);
    recycleTimer = null;
  }
  if (watchdogTimer) {
    clearInterval(watchdogTimer);
    watchdogTimer = null;
  }
  if (tunnelProc) {
    try { tunnelProc.kill(); } catch (_) {}
    tunnelProc = null;
  }

  failureCount = 0;
  currentUrl = null;
  console.log(`[${new Date().toLocaleTimeString()}] Spawning Pinggy tunnel...`);

  const proc = spawn('ssh', SSH_ARGS, {
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  tunnelProc = proc;

  proc.stdout.on('data', (chunk) => handleTunnelOutput(chunk.toString()));
  proc.stderr.on('data', (chunk) => handleTunnelOutput(chunk.toString()));

  proc.on('close', (code) => {
    if (shuttingDown || tunnelProc !== proc) return;
    if (!currentUrl) {
      retryDelay = Math.min(Math.round(retryDelay * 1.6), 120000);
    } else {
      retryDelay = 15000;
    }
    console.log(`Tunnel disconnected (exit code ${code}). Reconnecting in ${Math.round(retryDelay / 1000)}s...`);
    notifyTelegramError('Tunnel disconnected', `Pinggy tunnel closed (exit code ${code}). Reconnecting in ${Math.round(retryDelay / 1000)}s. The local engine on port ${TARGET_PORT} is not affected.`);
    setTimeout(startTunnel, retryDelay);
  });

  proc.on('error', (err) => {
    if (shuttingDown || tunnelProc !== proc) return;
    console.error(`Tunnel process error: ${err.message}. Retrying in 5s...`);
    notifyTelegramError('Tunnel process error', `${err.message}. Ensure SSH is installed. Retrying in 5s. The local engine on port ${TARGET_PORT} is not affected.`);
    setTimeout(startTunnel, 5000);
  });
}

function startWatchdog() {
  if (watchdogTimer) clearInterval(watchdogTimer);

  watchdogTimer = setInterval(() => {
    if (shuttingDown || !currentUrl) return;

    const req = https.get(currentUrl + '/health', { timeout: 15000 }, (res) => {
      res.resume();
      if (res.statusCode === 200) {
        failureCount = 0;
      } else {
        failureCount++;
        handleFailure();
      }
    });

    req.on('error', () => {
      failureCount++;
      handleFailure();
    });

    req.on('timeout', () => {
      req.destroy();
      failureCount++;
      handleFailure();
    });
  }, 45000);
}

function handleFailure() {
  if (failureCount >= 2) {
    console.log(`\n[Watchdog] Public URL (${currentUrl}) became unreachable. Recycling tunnel for a fresh link...`);
    notifyTelegramError('Public URL unreachable', `Health check failed for ${currentUrl}. Recycling the tunnel and creating a new link.`);
    failureCount = 0;
    if (tunnelProc) {
      try { tunnelProc.kill(); } catch (_) {}
    }
  }
}

startTunnel();

function cleanup() {
  shuttingDown = true;
  if (watchdogTimer) clearInterval(watchdogTimer);
  if (recycleTimer) clearTimeout(recycleTimer);
  console.log('\nStopping tunnel and keep-awake guard...');
  if (tunnelProc) {
    try { tunnelProc.kill(); } catch (_) {}
  }
  if (keepAwakeProc) {
    try { keepAwakeProc.kill(); } catch (_) {}
  }
  process.exit(0);
}

process.on('SIGINT', cleanup);
process.on('SIGTERM', cleanup);
