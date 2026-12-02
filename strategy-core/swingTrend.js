'use strict';

/**
 * strategy-core/swingTrend.js
 *
 * Mechanical Market Structure Tracking (BOS, CoCh, SPH, SPL, Retrace Threshold).
 * Direct JavaScript port of Benny Thadikaran's SwingTrend (https://github.com/BennyThadikaran/SwingTrend).
 *
 * Core Concepts:
 * - SPH (Swing Point High): Confirmed high before a pullback in an uptrend.
 * - SPL (Swing Point Low): Confirmed low before a bounce in a downtrend.
 * - BOS (Break of Structure): Close breaking beyond the recent SPH (UP) or SPL (DOWN).
 * - CoCh (Change of Character): Reversal price level. In uptrend, it's the pullback low that formed
 *   before the breakout; if violated, trend reverses to DOWN. In downtrend, vice versa.
 * - retrace_threshold_pct: Minimum retracement percentage required to qualify a BOS and establish
 *   a valid CoCh level (e.g. 5%).
 * - leg_count: Number of completed swing legs in the current trend.
 * - is_sideways: Whether price action has gone sideways (bars_since > sideways_threshold).
 */

class Swing {
  constructor(options = {}) {
    const {
      symbol = null,
      retrace_threshold_pct = 5.0,
      sideways_threshold = 20,
      minimum_bar_count = 40,
      on_breakout = null,
      on_reversal = null,
    } = options;

    this.symbol = symbol;
    this.trend = null; // 'UP' | 'DOWN' | null

    this.high = null;
    this.high_dt = null;
    this.low = null;
    this.low_dt = null;

    this.sph = null;
    this.sph_dt = null;
    this.spl = null;
    this.spl_dt = null;

    this.coc = null;
    this.coc_dt = null;

    this._retrace_threshold = retrace_threshold_pct ? retrace_threshold_pct / 100 : null;
    this.sideways_threshold = sideways_threshold;
    this.minimum_bar_count = minimum_bar_count;

    this.on_breakout = on_breakout;
    this.on_reversal = on_reversal;

    this._bars_since = 0;
    this._total_bar_count = 0;
    this._leg_count = 0;
  }

  get bars_since() {
    return this._bars_since;
  }

  get is_trend_stable() {
    return this._total_bar_count > this.minimum_bar_count;
  }

  get is_sideways() {
    return this._bars_since > this.sideways_threshold;
  }

  get leg_count() {
    return this._leg_count;
  }

  get retrace_threshold_pct() {
    return this._retrace_threshold ? this._retrace_threshold * 100 : null;
  }

  set retrace_threshold_pct(val) {
    this._retrace_threshold = val ? val / 100 : null;
  }

  reset() {
    this.trend = null;
    this.high = null;
    this.high_dt = null;
    this.low = null;
    this.low_dt = null;
    this.sph = null;
    this.sph_dt = null;
    this.spl = null;
    this.spl_dt = null;
    this.coc = null;
    this.coc_dt = null;
    this._bars_since = 0;
    this._total_bar_count = 0;
    this._leg_count = 0;
  }

  identify(date, high, low, close) {
    this._total_bar_count += 1;

    if (this.trend === null) {
      if (this.high === null || this.low === null) {
        this.high = high;
        this.low = low;
        this.high_dt = date;
        this.low_dt = date;
        return;
      }

      // Set initial trend when first bar high or low is broken by close
      if (close > this.high) {
        this.trend = 'UP';
        this.high = high;
        this.high_dt = date;
        this.coc = this.low;
        this.coc_dt = this.low_dt;
      } else if (close < this.low) {
        this.trend = 'DOWN';
        this.low = low;
        this.low_dt = date;
        this.coc = this.high;
        this.coc_dt = this.high_dt;
      }

      if (high > this.high) {
        this.high = high;
        this.high_dt = date;
      }
      if (low < this.low) {
        this.low = low;
        this.low_dt = date;
      }
      return;
    }

    if (this.trend === 'UP') {
      this._bars_since += 1;

      if (this.sph !== null) {
        if (this.high !== null && high > this.high) {
          this._bars_since = 0;
          this.high = high;
          this.high_dt = date;
        }

        if (this.low === null || low < this.low) {
          this.low = low;
          this.low_dt = date;
        }

        if (close > this.sph) {
          const retrace_pct = (this.low - this.sph) / this.sph;
          const sph = this.sph;
          this.sph = null;
          this.sph_dt = null;
          this._bars_since = 0;

          if (this._retrace_threshold && Math.abs(retrace_pct) < this._retrace_threshold) {
            return;
          }

          this.coc = this.low;
          this.coc_dt = this.low_dt;
          this._leg_count += 1;

          if (this.on_breakout) {
            this.on_breakout(this, {
              date,
              close,
              breakout_level: sph,
              coc: this.coc,
              retrace_pct,
              leg_count: this._leg_count,
            });
          }
          return;
        }
      }

      if (this.high !== null && high > this.high) {
        this._bars_since = 0;
        this.high = high;
        this.high_dt = date;
        this.low = low;
        this.low_dt = date;
      } else {
        if (this.sph === null) {
          this.sph = this.high;
          this.sph_dt = this.high_dt;
          this.low = null;
          this.low_dt = null;
          this._bars_since = 1;
        }

        if (this.low === null || low < this.low) {
          this.low = low;
          this.low_dt = date;
        }

        if (this.coc !== null && close < this.coc) {
          const price_level = this.coc;
          this._switch_downtrend(date, low);

          if (this.on_reversal) {
            this.on_reversal(this, {
              date,
              close,
              reversal_level: price_level,
              trend: 'DOWN',
            });
          }
        }
      }
      return;
    }

    if (this.trend === 'DOWN') {
      this._bars_since += 1;

      if (this.spl !== null) {
        if (this.low !== null && low < this.low) {
          this._bars_since = 0;
          this.low = low;
          this.low_dt = date;
        }

        if (this.high === null || high > this.high) {
          this.high = high;
          this.high_dt = date;
        }

        if (close < this.spl) {
          const retrace_pct = (this.high - this.spl) / this.spl;
          const spl = this.spl;
          this.spl = null;
          this.spl_dt = null;
          this._bars_since = 0;

          if (this._retrace_threshold && retrace_pct < this._retrace_threshold) {
            return;
          }

          this.coc = this.high;
          this.coc_dt = this.high_dt;
          this._leg_count += 1;

          if (this.on_breakout) {
            this.on_breakout(this, {
              date,
              close,
              breakout_level: spl,
              coc: this.coc,
              retrace_pct,
              leg_count: this._leg_count,
            });
          }
          return;
        }
      }

      if (this.low !== null && low < this.low) {
        this._bars_since = 0;
        this.low = low;
        this.low_dt = date;
        this.high = high;
        this.high_dt = date;
      } else {
        if (this.spl === null) {
          this.spl = this.low;
          this.spl_dt = this.low_dt;
          this.high = null;
          this.high_dt = null;
          this._bars_since = 1;
        }

        if (this.high === null || high > this.high) {
          this.high = high;
          this.high_dt = date;
        }

        if (this.coc !== null && close > this.coc) {
          const price_level = this.coc;
          this._switch_uptrend(date, high);

          if (this.on_reversal) {
            this.on_reversal(this, {
              date,
              close,
              reversal_level: price_level,
              trend: 'UP',
            });
          }
        }
      }
    }
  }

  _switch_downtrend(date, low) {
    this.trend = 'DOWN';
    this.coc = this.high;
    this.coc_dt = this.high_dt;
    this.high = null;
    this.high_dt = null;
    this.sph = null;
    this.sph_dt = null;
    this.low = low;
    this.low_dt = date;
    this._bars_since = 0;
    this._leg_count = 0;
  }

  _switch_uptrend(date, high) {
    this.trend = 'UP';
    this.coc = this.low;
    this.coc_dt = this.low_dt;
    this.low = null;
    this.low_dt = null;
    this.spl = null;
    this.spl_dt = null;
    this.high = high;
    this.high_dt = date;
    this._bars_since = 0;
    this._leg_count = 0;
  }
}

module.exports = { Swing };
