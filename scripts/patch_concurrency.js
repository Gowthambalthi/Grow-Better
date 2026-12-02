const fs = require('fs');
let code = fs.readFileSync('Server.js', 'utf8');

const target = `let _lastOffMarketPy = 0;
function runPythonCatalystEngine() {
  const sessionStatus = catalystAlerter.getMarketSessionStatus ? catalystAlerter.getMarketSessionStatus() : null;
  const isMarketHours = sessionStatus ? sessionStatus.isMarketHours : false;
  if (!isMarketHours) {
    if (Date.now() - _lastOffMarketPy < 10000) return; // 10s cadence outside market hours
    _lastOffMarketPy = Date.now();
  }
  execPy('python scripts/connect_live_news_wire.py', (err) => {
    if (err && !err.killed) console.warn('[connect_live_news_wire] note:', err.message);
    global._cachedOvernightTop5 = null;
    _catalystsResponseCache.data = null;
    _catalystsResponseCache.time = 0;
    execPy('python scripts/institutional_catalyst_engine.py', (err2) => {
      if (err2 && !err2.killed) console.warn('[institutional_catalyst_engine] note:', err2.message);
      global._cachedOvernightTop5 = null;
      _catalystsResponseCache.data = null;
      _catalystsResponseCache.time = 0;
      try {
        const top5File = path.join(__dirname, 'data', 'news', 'top5_catalysts_verified.json');
        if (fs.existsSync(top5File)) {
          const tData = JSON.parse(fs.readFileSync(top5File, 'utf8'));
          if (tData && Array.isArray(tData.catalysts)) {
            broadcastScalpingEvent('catalysts-update', {
              catalysts: tData.catalysts,
              ts: Date.now()
            });
          }
        }
      } catch (_) {}
    });
  });
}`;

const replacement = `let _lastOffMarketPy = 0;
let _runningPyCatalyst = false;
let _runningPyCatalystStart = 0;
function runPythonCatalystEngine() {
  if (_runningPyCatalyst) {
    if (Date.now() - _runningPyCatalystStart > 45000) {
      _runningPyCatalyst = false; // reset hung lock
    } else {
      return;
    }
  }
  const sessionStatus = catalystAlerter.getMarketSessionStatus ? catalystAlerter.getMarketSessionStatus() : null;
  const isMarketHours = sessionStatus ? sessionStatus.isMarketHours : false;
  if (!isMarketHours) {
    if (Date.now() - _lastOffMarketPy < 30000) return; // 30s cadence outside market hours
    _lastOffMarketPy = Date.now();
  }
  _runningPyCatalyst = true;
  _runningPyCatalystStart = Date.now();
  execPy('python scripts/connect_live_news_wire.py', (err) => {
    if (err && !err.killed) console.warn('[connect_live_news_wire] note:', err.message);
    global._cachedOvernightTop5 = null;
    _catalystsResponseCache.data = null;
    _catalystsResponseCache.time = 0;
    execPy('python scripts/institutional_catalyst_engine.py', (err2) => {
      _runningPyCatalyst = false;
      if (err2 && !err2.killed) console.warn('[institutional_catalyst_engine] note:', err2.message);
      global._cachedOvernightTop5 = null;
      _catalystsResponseCache.data = null;
      _catalystsResponseCache.time = 0;
      try {
        const top5File = path.join(__dirname, 'data', 'news', 'top5_catalysts_verified.json');
        if (fs.existsSync(top5File)) {
          const tData = JSON.parse(fs.readFileSync(top5File, 'utf8'));
          if (tData && Array.isArray(tData.catalysts)) {
            broadcastScalpingEvent('catalysts-update', {
              catalysts: tData.catalysts,
              ts: Date.now()
            });
          }
        }
      } catch (_) {}
    });
  });
}`;

// Also throttle runStrangleTrackerSync
const targetStrangle = `let _lastStrangleTrackTime = 0;
function runStrangleTrackerSync() {`;

const replaceStrangle = `let _lastStrangleTrackTime = 0;
let _runningStrangleSync = false;
let _runningStrangleSyncStart = 0;
function runStrangleTrackerSync() {
  if (_runningStrangleSync) {
    if (Date.now() - _runningStrangleSyncStart > 45000) {
      _runningStrangleSync = false;
    } else {
      return;
    }
  }
  _runningStrangleSync = true;
  _runningStrangleSyncStart = Date.now();`;

const targetStrangleEnd = `      try {
        const angelMultiFeed = require('./common/market/angelMultiFeedManager');
        angelMultiFeed.loadStrangleTracker();
      } catch (_) {}
    });
  });
}`;

const replaceStrangleEnd = `      _runningStrangleSync = false;
      try {
        const angelMultiFeed = require('./common/market/angelMultiFeedManager');
        angelMultiFeed.loadStrangleTracker();
      } catch (_) {}
    });
  });
}`;

code = code.replace(target, replacement);
code = code.replace(targetStrangle, replaceStrangle);
code = code.replace(targetStrangleEnd, replaceStrangleEnd);

fs.writeFileSync('Server.js', code, 'utf8');
console.log('Successfully patched Server.js concurrency locks');
