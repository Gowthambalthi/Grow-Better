/**
 * scripts/server_supervisor.js
 * ----------------------------
 * Resilient Auto-Restart Supervisor for OpenAlgo Server.js.
 * Ensures the trading server NEVER stays stopped:
 * - If Server.js crashes, encounters an error, or stops unexpectedly,
 *   it automatically restarts within 2 seconds.
 * - Handles graceful termination on Ctrl+C (SIGINT / SIGTERM).
 */

const { spawn, execSync } = require('child_process');
const path = require('path');

let childProcess = null;
let restartCount = 0;
let isShuttingDown = false;

function cleanPortHolder(port = 3000) {
  if (process.platform !== 'win32') return;
  try {
    const out = execSync(`netstat -ano | findstr :${port}`, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
    const lines = out.split('\n');
    for (const line of lines) {
      if (line.includes('LISTENING') || line.includes('LISTEN')) {
        const parts = line.trim().split(/\s+/);
        const pid = parts[parts.length - 1];
        if (pid && pid !== String(process.pid) && pid !== '0') {
          console.log(`[Supervisor] 🧹 Clearing lingering holder PID ${pid} on port ${port}...`);
          try {
            execSync(`taskkill /F /PID ${pid} /T`, { stdio: 'ignore' });
          } catch (_) {}
        }
      }
    }
  } catch (_) {}
}

function startServer() {
  if (isShuttingDown) return;
  cleanPortHolder(3000);

  restartCount++;
  console.log(`\n========================================================`);
  console.log(`[Supervisor] 🚀 Starting Server.js (Instance #${restartCount}) at ${new Date().toLocaleTimeString()}...`);
  console.log(`========================================================\n`);

  childProcess = spawn(process.execPath, [path.join(__dirname, '..', 'Server.js')], {
    stdio: 'inherit',
    cwd: path.join(__dirname, '..'),
    env: {
      ...process.env,
      PORT: '3000',
      GB_SKIP_INSTANCE_LOCK: '0'
    }
  });

  childProcess.on('exit', (code, signal) => {
    childProcess = null;
    if (isShuttingDown) {
      console.log('[Supervisor] Clean shutdown completed.');
      process.exit(0);
      return;
    }

    console.warn(`\n[Supervisor] ⚠️ Server.js stopped (exit code: ${code}, signal: ${signal}).`);
    cleanPortHolder(3000);
    console.log(`[Supervisor] 🔄 Automatically restarting Server.js in 2 seconds...\n`);
    setTimeout(startServer, 2000);
  });

  childProcess.on('error', (err) => {
    console.error(`[Supervisor] Process error:`, err.message);
    if (!isShuttingDown) {
      setTimeout(startServer, 3000);
    }
  });
}

function handleShutdown(sig) {
  isShuttingDown = true;
  console.log(`\n[Supervisor] Received ${sig}. Gracefully shutting down...`);
  if (childProcess) {
    if (process.platform === 'win32') {
      try {
        const { execSync } = require('child_process');
        execSync(`taskkill /F /PID ${childProcess.pid} /T`, { stdio: 'ignore' });
      } catch (_) {}
    } else {
      childProcess.kill('SIGTERM');
    }
  }
  process.exit(0);
}

process.on('SIGINT', () => handleShutdown('SIGINT'));
process.on('SIGTERM', () => handleShutdown('SIGTERM'));

startServer();
