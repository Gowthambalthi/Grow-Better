import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

with open('data/ohlcv_3y/PFC.json') as f:
    raw = json.load(f)

candles = raw['candles']
idx_sig = [i for i, d in enumerate(candles) if d[0].startswith('2024-05-24')][0]

sub = candles[idx_sig - 65 : idx_sig + 15]
dates = [c[0][:10] for c in sub]
opens = [c[1] for c in sub]
highs = [c[2] for c in sub]
lows = [c[3] for c in sub]
closes = [c[4] for c in sub]
vols = [c[5] for c in sub]

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8), gridspec_kw={'height_ratios': [3, 1]}, facecolor='#0d1117')
ax1.set_facecolor('#0d1117')
ax2.set_facecolor('#0d1117')

for i in range(len(sub)):
    color = '#26a69a' if closes[i] >= opens[i] else '#ef5350'
    ax1.plot([i, i], [lows[i], highs[i]], color=color, linewidth=1.2)
    body_bottom = min(opens[i], closes[i])
    body_height = max(abs(closes[i] - opens[i]), 0.5)
    rect = patches.Rectangle((i - 0.35, body_bottom), 0.7, body_height, facecolor=color, edgecolor=color)
    ax1.add_patch(rect)
    vrect = patches.Rectangle((i - 0.35, 0), 0.7, vols[i], facecolor=color, alpha=0.7)
    ax2.add_patch(vrect)

sig_idx_in_sub = 65
rim_level = 477.8
ax1.axhline(rim_level, color='#26a69a', linestyle='--', linewidth=1.8, label=f'Rim Ceiling Pivot (Rs {rim_level:.1f})')

# Annotate Handle Length
# Right rim was around index 55 (10 bars of handle)
ax1.axvspan(55, sig_idx_in_sub - 1, color='#61afef', alpha=0.15, label='Valid Handle Length: 10 Sessions (>= 5 bars)')
ax1.annotate('VALID HANDLE DURATION (10 Bars)\nTight Consolidation + Volume Dry-Up (VDU)\nInstitutions Absorb Overhead Supply',
             xy=(60, 460), xytext=(35, 495),
             arrowprops=dict(facecolor='#61afef', edgecolor='#61afef', shrink=0.08, width=1.5, headwidth=6),
             color='#61afef', fontsize=10, fontweight='bold',
             bbox=dict(boxstyle='round,pad=0.3', facecolor='#152238', edgecolor='#61afef'))

# Annotate U-basin
ax1.annotate('Rounded U-Basin (Not V-Shape)\nAccumulation Base',
             xy=(30, 390), xytext=(15, 340),
             arrowprops=dict(facecolor='#98c379', edgecolor='#98c379', shrink=0.08, width=1.5, headwidth=6),
             color='#98c379', fontsize=10, fontweight='bold',
             bbox=dict(boxstyle='round,pad=0.3', facecolor='#1a2d24', edgecolor='#98c379'))

# Annotate Breakout
ax1.annotate('High-Conviction Breakout\nClose > Rim with Volume',
             xy=(sig_idx_in_sub, 485), xytext=(sig_idx_in_sub - 10, 520),
             arrowprops=dict(facecolor='#e5c07b', edgecolor='#e5c07b', shrink=0.08, width=1.5, headwidth=6),
             color='#e5c07b', fontsize=10, fontweight='bold',
             bbox=dict(boxstyle='round,pad=0.3', facecolor='#2d2a1a', edgecolor='#e5c07b'))

ax1.set_title("TEXTBOOK VALID CUP & HANDLE: Adequate Handle Length (10 Bars) & VDU Absorption (PFC)", 
              color='#ffffff', fontsize=14, fontweight='bold', pad=15)
ax1.set_ylabel("Price (INR)", color='#c9d1d9', fontsize=11)
ax1.tick_params(colors='#8b949e')
ax1.grid(True, color='#21262d', linestyle=':', alpha=0.6)
ax1.legend(loc='upper left', facecolor='#161b22', edgecolor='#30363d', labelcolor='#ffffff')

ax2.set_ylabel("Volume", color='#c9d1d9', fontsize=11)
ax2.tick_params(colors='#8b949e')
ax2.grid(True, color='#21262d', linestyle=':', alpha=0.6)
step = max(1, len(dates) // 8)
ax2.set_xticks(range(0, len(dates), step))
ax2.set_xticklabels([dates[i] for i in range(0, len(dates), step)], color='#8b949e', rotation=25)
ax1.set_xticks(range(0, len(dates), step))
ax1.set_xticklabels([])

plt.tight_layout()
out_path = 'C:/Users/goutham/.gemini/antigravity/brain/9c0e395d-4da1-41cb-8c07-6407a7c69969/textbook_valid_handle_pfc.png'
plt.savefig(out_path, dpi=160, facecolor=fig.get_facecolor(), edgecolor='none')
plt.close()
print("Saved textbook valid handle chart to:", out_path)
