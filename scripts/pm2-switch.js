'use strict';

/**
 * MOVE THE RUNNING SERVER UNDER PM2 — safely, once.
 *
 * The box has been serving on port 4000 from a bare `node Server.js` started by a VBS launcher.
 * That process has no supervisor: if it throws, nothing restarts it, and after a reboot it is
 * simply gone. PM2 is installed and `ecosystem.config.js` is ready, but PM2 can only supervise a
 * process it started, so the switch costs one restart of the server.
 *
 * Run it AFTER the session closes (15:30 IST). The script refuses to run inside the session
 * unless `--force` is passed, because a restart mid-session is a gap in the feed and this is a
 * trading server, not a website.
 *
 * WHAT IT WILL NOT DO: kill something it cannot identify. Before stopping anything it reads the
 * listener's command line and refuses unless that process is node running Server.js. A port number
 * is not proof of ownership, and the cost of being wrong here is killing an unrelated service.
 *
 *   node scripts/pm2-switch.js --dry-run     # show what it would do, change nothing
 *   node scripts/pm2-switch.js               # after close; refuses during the session
 *   node scripts/pm2-switch.js --force       # during the session, on purpose
 */

const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const http = require('http');

const ROOT = path.resolve(__dirname, '..');
// THIS SHELL EXPORTS PORT=0. `Number(process.env.PORT || 4000)` reads that as the real port 0 and
// the first run went looking for a listener on port 0, found none, and tried to start a second
// server beside the live one. A non-positive port is an UNSET port, never a port.
const RAW_PORT = Number(process.env.PORT);
const PORT = Number.isFinite(RAW_PORT) && RAW_PORT > 0 ? RAW_PORT : 4000;
const APP_NAME = 'growbetter-live';
const DRY = process.argv.includes('--dry-run');
const FORCE = process.argv.includes('--force');
const LOG_DIR = path.join(ROOT, 'logs');
const LOG = path.join(LOG_DIR, 'pm2-switch.log');

fs.mkdirSync(LOG_DIR, { recursive: true });
const log = (msg) => {
  const line = '[' + new Date().toISOString() + '] ' + msg;
  console.log(line);
  try { fs.appendFileSync(LOG, line + '\n'); } catch (_) {}
};

function sh(cmd) {
  try { return { ok: true, out: String(execSync(cmd, { cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe'] })).trim() }; }
  catch (e) {
    return { ok: false, out: String((e.stdout || '') + (e.stderr || '')).trim() || String(e.message) };
  }
}

/** IST minute-of-day, from the machine's own clock (this box runs IST). */
function istMinute() {
  const d = new Date();
  return d.getHours() * 60 + d.getMinutes();
}

function sessionOpen() {
  const m = istMinute();
  const day = new Date().getDay();               // 0 Sun, 6 Sat
  if (day === 0 || day === 6) return false;
  return m >= 9 * 60 + 15 && m < 15 * 60 + 30;
}

/** The PID listening on PORT, or null. */
function listenerPid() {
  const r = sh('netstat -ano');
  if (!r.ok) return null;
  for (const line of r.out.split(/\r?\n/)) {
    if (!/LISTENING/i.test(line)) continue;
    const cols = line.trim().split(/\s+/);
    const addr = cols[1] || '';
    if (!addr.endsWith(':' + PORT)) continue;
    const pid = Number(cols[cols.length - 1]);
    if (Number.isFinite(pid) && pid > 0) return pid;
  }
  return null;
}

// THE COMMAND LINE IS THE IDENTITY CHECK, so it has to work. `wmic` is deprecated and on this
// build it returns nothing — which read as "not our process" and refused every run. PowerShell's
// CIM reads another process's command line without elevation, which is what this needs.
function commandLineOf(pid) {
  const ps = sh('powershell -NoProfile -Command "(Get-CimInstance Win32_Process -Filter \'ProcessId=' +
    pid + '\').CommandLine"');
  if (ps.ok && ps.out && !/^\s*$/.test(ps.out)) return ps.out.trim();
  const wm = sh('wmic process where "ProcessId=' + pid + '" get CommandLine /value');
  const m = wm.ok ? wm.out.match(/CommandLine=(.*)/i) : null;
  return m ? m[1].trim() : '';
}

function health(timeoutMs = 2500) {
  return new Promise((resolve) => {
    const req = http.get({ host: '127.0.0.1', port: PORT, path: '/health', timeout: timeoutMs }, (res) => {
      let body = '';
      res.on('data', (c) => { body += c; });
      res.on('end', () => resolve({ ok: res.statusCode === 200, status: res.statusCode, body: body.slice(0, 200) }));
    });
    req.on('timeout', () => { req.destroy(); resolve({ ok: false, status: null, body: 'timeout' }); });
    req.on('error', (e) => resolve({ ok: false, status: null, body: e.message }));
  });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// PM2 IS NOT ALWAYS ON PATH. A scheduled task does not inherit an interactive shell's PATH, and
// `pm2` here is the npm shim under %APPDATA%\npm. Resolve it once, by trying it rather than by
// assuming, so the unattended run cannot fail on a PATH difference it never had.
function pm2Bin() {
  if (sh('pm2 --version').ok) return 'pm2';
  const shim = path.join(process.env.APPDATA || '', 'npm', 'pm2.cmd');
  if (fs.existsSync(shim)) return '"' + shim + '"';
  return null;
}

// THE WAY BACK. If PM2 cannot serve, the box must not be left with no server at all: the previous
// launcher is still on disk and uses the same env the ecosystem file declares. Restored only when
// NOTHING holds the port — starting a second Server.js beside a booting one would just fight it.
function restoreLegacy(reason) {
  log('FALLBACK: ' + reason);
  if (listenerPid() !== null) {
    log('not launching the previous launcher: something already holds port ' + PORT);
    return;
  }
  const vbs = path.join(ROOT, 'start_background.vbs');
  if (!fs.existsSync(vbs)) { log('no start_background.vbs to fall back to'); return; }
  const r = sh('wscript "' + vbs + '"');
  log('restored the previous launcher: ' + (r.ok ? 'launched' : r.out));
}

async function waitFor(fn, ms, step = 500) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    if (await fn()) return true;
    await sleep(step);
  }
  return false;
}

async function main() {
  log('--- pm2-switch start (dry=' + DRY + ', port=' + PORT + ') ---');

  if (sessionOpen() && !FORCE && !DRY) {
    log('REFUSED: the session is open (09:15-15:30 IST). Re-run after close, or pass --force.');
    process.exit(2);
  }

  const pid = listenerPid();
  if (!pid) {
    log('nothing is listening on ' + PORT + ' — starting it under PM2 instead of adopting.');
  } else {
    const cmd = commandLineOf(pid);
    log('listener on ' + PORT + ' is pid ' + pid + ': ' + (cmd || '(command line unreadable)'));
    const isOurs = /node(\.exe)?/i.test(cmd) && /Server\.js/i.test(cmd);
    if (!isOurs) {
      log('REFUSED: that process is not node running Server.js. Not touching it.');
      process.exit(3);
    }
    if (DRY) {
      log('dry run: verified pid ' + pid + ' is node running Server.js; would stop it, start PM2, and check /health. Nothing changed.');
      return;
    }

    log('stopping pid ' + pid + ' (graceful first)');
    sh('taskkill /PID ' + pid);
    const gone = await waitFor(() => listenerPid() === null, 10000);
    if (!gone) {
      log('still listening after 10s — forcing');
      sh('taskkill /PID ' + pid + ' /F');
      await waitFor(() => listenerPid() === null, 10000);
    }
    if (listenerPid() !== null) {
      log('FAILED: port ' + PORT + ' is still held; not starting a second server on it.');
      process.exit(4);
    }
    log('port ' + PORT + ' is free');
  }

  // DRY RUN STOPS HERE. The first version only returned inside the "a listener exists" branch, so
  // `--dry-run` on a free port went on to start PM2 and `pm2 save` — exactly the side effect a dry
  // run exists to prevent. The guard is now on the path, not on one branch of it.
  if (DRY) {
    log('dry run: nothing is listening on ' + PORT + '; would start it under PM2 and check /health. Nothing changed.');
    return;
  }

  const PM2 = pm2Bin();
  if (!PM2) {
    log('FAILED: pm2 not found on PATH or in %APPDATA%\\npm');
    restoreLegacy('pm2 is not available');
    process.exit(5);
  }
  log('pm2 binary: ' + PM2);

  const has = sh(PM2 + ' describe ' + APP_NAME);
  const startCmd = has.ok ? (PM2 + ' restart ' + APP_NAME + ' --update-env') : (PM2 + ' start ecosystem.config.js');
  log('pm2: ' + startCmd);
  const started = sh(startCmd);
  if (!started.ok) {
    log('FAILED to start under PM2: ' + started.out);
    restoreLegacy('PM2 could not start the app');
    process.exit(5);
  }

  // HEALTH FIRST, SAVE SECOND. `pm2 save` writes the process list that `pm2 resurrect` restores at
  // boot; saving a process that cannot serve means every reboot restores a broken state.
  const up = await waitFor(async () => (await health()).ok, 60000, 1000);
  const h = await health();
  if (!up) {
    log('FAILED: /health did not answer on ' + PORT + ' within 60s (' + h.body + ') — NOT saved; ' +
      'the boot list still holds whatever worked last.');
    restoreLegacy('PM2 started but /health never answered');
    process.exit(6);
  }
  log('OK: /health ' + h.status + ' ' + h.body);

  const saved = sh(PM2 + ' save');
  log('pm2 save: ' + (saved.ok ? 'ok' : saved.out));

  const list = sh(PM2 + ' list');
  log('pm2 list:\n' + list.out);
  log('--- pm2-switch done ---');
}

main().catch((e) => { log('CRASH: ' + (e && e.stack || e)); process.exit(1); });
