'use strict';

/**
 * BRING THE SERVER BACK AT LOGON.
 *
 * `pm2 resurrect` restores the saved process list, but it is not a guarantee: a dump that is
 * missing, a PM2 daemon that was not running, or an app that crashed on start all leave the box
 * with no server and no alert. This checks the outcome instead of trusting the command, and
 * falls back to starting the app from `ecosystem.config.js`.
 *
 * It is deliberately quiet and non-fatal: running at logon, a failure here must never hold up
 * the desktop. Everything it learns goes to logs/pm2-boot.log.
 *
 *   node scripts/pm2-boot.js
 */

const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const http = require('http');

const ROOT = path.resolve(__dirname, '..');
const APP = 'growbetter-live';
const RAW_PORT = Number(process.env.PORT);
const PORT = Number.isFinite(RAW_PORT) && RAW_PORT > 0 ? RAW_PORT : 4000;
const LOG_DIR = path.join(ROOT, 'logs');
const LOG = path.join(LOG_DIR, 'pm2-boot.log');

fs.mkdirSync(LOG_DIR, { recursive: true });
const log = (m) => {
  const line = '[' + new Date().toISOString() + '] ' + m;
  try { fs.appendFileSync(LOG, line + '\n'); } catch (_) {}
};

function sh(cmd) {
  try { return { ok: true, out: String(execSync(cmd, { cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe'] })).trim() }; }
  catch (e) { return { ok: false, out: String((e.stdout || '') + (e.stderr || '')).trim() || String(e.message) }; }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// A logon process does not always inherit the shell PATH, and `pm2` is an npm shim. Resolve it by
// trying it, then by its known location, so a PATH difference cannot leave the box with no server.
function pm2Bin() {
  if (sh('pm2 --version').ok) return 'pm2';
  const shim = path.join(process.env.APPDATA || '', 'npm', 'pm2.cmd');
  if (fs.existsSync(shim)) return '"' + shim + '"';
  return 'pm2';
}

function healthy(timeout = 3000) {
  return new Promise((resolve) => {
    const req = http.get({ host: '127.0.0.1', port: PORT, path: '/health', timeout }, (res) => {
      res.resume();
      res.on('end', () => resolve(res.statusCode === 200));
    });
    req.on('timeout', () => { req.destroy(); resolve(false); });
    req.on('error', () => resolve(false));
  });
}

function onlineInPm2(PM2) {
  const r = sh(PM2 + ' jlist');
  if (!r.ok) return false;
  try {
    const list = JSON.parse(r.out);
    const app = list.find((p) => p && p.name === APP);
    return !!app && app.pm2_env && app.pm2_env.status === 'online';
  } catch (_) { return false; }
}

(async () => {
  log('--- pm2-boot start ---');
  const PM2 = pm2Bin();
  log('pm2 binary: ' + PM2);
  const res = sh(PM2 + ' resurrect');
  log('pm2 resurrect: ' + (res.ok ? 'ok' : res.out));
  await sleep(3000);

  if (!onlineInPm2(PM2)) {
    log(APP + ' is not online after resurrect — starting from ecosystem.config.js');
    const st = sh(PM2 + ' start ecosystem.config.js');
    log('pm2 start: ' + (st.ok ? 'ok' : st.out));
    await sleep(5000);
  }

  let up = false;
  for (let i = 0; i < 30 && !up; i++) { up = await healthy(); if (!up) await sleep(1000); }
  log(up ? 'OK: /health answers on ' + PORT : 'WARNING: /health silent on ' + PORT + ' — the app may still be starting');
  if (up) log('pm2 save: ' + (sh(PM2 + ' save').ok ? 'ok' : 'failed'));
  log('--- pm2-boot done ---');
})();
