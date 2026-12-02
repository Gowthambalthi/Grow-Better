import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

# Load LTTS data
with open('data/ohlcv_3y/LTTS.json') as f:
    raw = json.load(f)

candles = raw['candles']
idx_sig = [i for i, d in enumerate(candles) if d[0].startswith('2024-04-03')][0]

# Take window from index 100 to index 145 (around the breakout)
sub = candles[idx_sig - 28 : idx_sig + 15]
dates = [c[0][:10] for c in sub]
opens = [c[1] for c in sub]
highs = [c[2] for c in sub]
lows = [c[3] for c in sub]
closes = [c[4] for c in sub]
vols = [c[5] for c in sub]

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8), gridspec_kw={'height_ratios': [3, 1]}, facecolor='#0d1117')
ax1.set_facecolor('#0d1117')
ax2.set_facecolor('#0d1117')

# Plot Candles
for i in range(len(sub)):
    color = '#26a69a' if closes[i] >= opens[i] else '#ef5350'
    # wick
    ax1.plot([i, i], [lows[i], highs[i]], color=color, linewidth=1.2)
    # body
    body_bottom = min(opens[i], closes[i])
    body_height = max(abs(closes[i] - opens[i]), 1.0)
    rect = patches.Rectangle((i - 0.35, body_bottom), 0.7, body_height, facecolor=color, edgecolor=color)
    ax1.add_patch(rect)
    # volume
    vrect = patches.Rectangle((i - 0.35, 0), 0.7, vols[i], facecolor=color, alpha=0.7)
    ax2.add_patch(vrect)

# Draw Resistance Ceiling
res_level = 5678.9
sig_idx_in_sub = 28
ax1.axhline(res_level, color='#e06c75', linestyle='--', linewidth=1.8, label=f'Base Resistance Ceiling (Rs {res_level:.1f})')

# Annotate V-Spike / No Handle
# Low was at index idx_sig - 9 (around sub index 19)
ax1.annotate('V-Spike Run-Up from Base Low\n(Rs 5125 straight to ceiling in 8 bars)', 
             xy=(19, 5125), xytext=(8, 4900),
             arrowprops=dict(facecolor='#f39c12', edgecolor='#f39c12', shrink=0.08, width=1.5, headwidth=6),
             color='#f39c12', fontsize=10, fontweight='bold',
             bbox=dict(boxstyle='round,pad=0.3', facecolor='#1f2430', edgecolor='#f39c12'))

# Highlight Handle Region (or lack thereof)
ax1.annotate('NO HANDLE! (Only 1-2 bars)\nDEFECTIVE: Handle Length < 5 bars\n"Handle to Less" -> REJECTED',
             xy=(sig_idx_in_sub, 5756), xytext=(sig_idx_in_sub - 12, 6050),
             arrowprops=dict(facecolor='#ff5252', edgecolor='#ff5252', shrink=0.08, width=2, headwidth=8),
             color='#ff5252', fontsize=11, fontweight='bold',
             bbox=dict(boxstyle='round,pad=0.4', facecolor='#2c1b1d', edgecolor='#ff5252', linewidth=1.5))

# Annotate the False Breakout & Gap Down Trap
ax1.annotate('Exhaustion Trap: Day-10 Gap Down\n(-5.05% Stop Hit)', 
             xy=(sig_idx_in_sub + 7, 5545), xytext=(sig_idx_in_sub + 3, 5350),
             arrowprops=dict(facecolor='#e74c3c', edgecolor='#e74c3c', shrink=0.08, width=1.5, headwidth=6),
             color='#e74c3c', fontsize=10, fontweight='bold',
             bbox=dict(boxstyle='round,pad=0.3', facecolor='#1f2430', edgecolor='#e74c3c'))

# Formatting
ax1.set_title("WHY LTTS FAILED: Absence of Handle Length ('Handle to Less') & V-Spike Exhaustion", 
              color='#ffffff', fontsize=14, fontweight='bold', pad=15)
ax1.set_ylabel("Price (INR)", color='#c9d1d9', fontsize=11)
ax1.tick_params(colors='#8b949e')
ax1.grid(True, color='#21262d', linestyle=':', alpha=0.6)
ax1.legend(loc='upper left', facecolor='#161b22', edgecolor='#30363d', labelcolor='#ffffff')

# Subplot 2 formatting
ax2.set_ylabel("Volume", color='#c9d1d9', fontsize=11)
ax2.tick_params(colors='#8b949e')
ax2.grid(True, color='#21262d', linestyle=':', alpha=0.6)
step = max(1, len(dates) // 8)
ax2.set_xticks(range(0, len(dates), step))
ax2.set_xticklabels([dates[i] for i in range(0, len(dates), step)], color='#8b949e', rotation=25)
ax1.set_xticks(range(0, len(dates), step))
ax1.set_xticklabels([])

plt.tight_layout()
out_path = 'C:/Users/goutham/.gemini/antigravity/brain/9c0e395d-4da1-41cb-8c07-6407a7c69969/handle_length_audit_ltts.png'
plt.savefig(out_path, dpi=160, facecolor=fig.get_facecolor(), edgecolor='none')
plt.close()
print("Saved visual audit chart to:", out_path)
