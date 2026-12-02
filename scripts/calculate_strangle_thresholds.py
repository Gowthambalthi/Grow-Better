import math

def calculate_strangle_thresholds():
    # NIFTY Parameters
    nf_spot = 25323.15
    nf_lot = 25
    nf_margin = 48500
    nf_ce_entry = 60.1
    nf_pe_entry = 72.0
    nf_ce_hedge = 22.0
    nf_pe_hedge = 28.1
    
    # BANKNIFTY Parameters
    bn_spot = 62204.10
    bn_lot = 15
    bn_margin = 55000
    bn_ce_entry = 235.0
    bn_pe_entry = 238.0
    bn_ce_hedge = 74.8
    bn_pe_hedge = 77.3
    
    # 1. Net credit
    nf_net_credit_pts = (nf_ce_entry + nf_pe_entry) - (nf_ce_hedge + nf_pe_hedge)
    nf_max_profit = nf_net_credit_pts * nf_lot
    
    bn_net_credit_pts = (bn_ce_entry + bn_pe_entry) - (bn_ce_hedge + bn_pe_hedge)
    bn_max_profit = bn_net_credit_pts * bn_lot
    
    # 2. SL points (25% on sold leg)
    nf_ce_sl_pts = nf_ce_entry * 0.25 # 15.025 pts
    nf_pe_sl_pts = nf_pe_entry * 0.25 # 18.0 pts
    
    bn_ce_sl_pts = bn_ce_entry * 0.25 # 58.75 pts
    bn_pe_sl_pts = bn_pe_entry * 0.25 # 59.5 pts
    
    # Delta of 1.0% OTM option typically ~0.20 to 0.25
    # Delta of 1.2% OTM BANKNIFTY option typically ~0.22 to 0.28
    
    # Approximate index move to expand premium by 25%:
    # dPremium = Delta * dSpot
    # dSpot = dPremium / Delta
    
    # For NIFTY CE:
    # dPremium = 15.025 pts. If Delta = 0.22 -> dSpot = 15.025 / 0.22 = ~68.3 pts
    # 68.3 / 25323 = +0.27% move
    # If Delta = 0.25 -> dSpot = 15.025 / 0.25 = ~60.1 pts = +0.24% move
    # If Delta = 0.30 -> dSpot = 15.025 / 0.30 = ~50.1 pts = +0.20% move
    
    # Let's print precise scenarios
    print("="*60)
    print("09:20 AM STRANGLE ENGINE: MATHEMATICAL RISK/REWARD SPEC")
    print("="*60)
    print(f"NIFTY Spot: {nf_spot:.2f} | Capital: Rs {nf_margin:,}")
    print(f"  Max Profit (Full Theta): Rs {nf_max_profit:,.2f} ({nf_max_profit/nf_margin*100:.2f}% ROI)")
    print(f"  Sold CE: Entry Rs {nf_ce_entry:.1f} -> 25% SL at Rs {nf_ce_entry*1.25:.1f} (Loss: Rs {nf_ce_sl_pts*nf_lot:.2f})")
    print(f"  Sold PE: Entry Rs {nf_pe_entry:.1f} -> 25% SL at Rs {nf_pe_entry*1.25:.1f} (Loss: Rs {nf_pe_sl_pts*nf_lot:.2f})")
    
    # Scenario 1: One Leg Hit SL, Other Leg Decays (Standard Trending Day)
    # If Call SL hit (-15.0 pts), Put decays by say 35% (+25.2 pts)
    # Hedge CE gains say +6 pts, Hedge PE loses -10 pts
    # Net PnL is often near FLAT or slight profit/loss!
    
    print("\nBANKNIFTY Spot: {0:.2f} | Capital: Rs {1:,}".format(bn_spot, bn_margin))
    print(f"  Max Profit (Full Theta): Rs {bn_max_profit:,.2f} ({bn_max_profit/bn_margin*100:.2f}% ROI)")
    print(f"  Sold CE: Entry Rs {bn_ce_entry:.1f} -> 25% SL at Rs {bn_ce_entry*1.25:.1f} (Loss: Rs {bn_ce_sl_pts*bn_lot:.2f})")
    print(f"  Sold PE: Entry Rs {bn_pe_entry:.1f} -> 25% SL at Rs {bn_pe_entry*1.25:.1f} (Loss: Rs {bn_pe_sl_pts*bn_lot:.2f})")
    
    # Worst case: Both SLs hit (severe intraday V-shape whipsaw)
    nf_worst_loss = (nf_ce_sl_pts + nf_pe_sl_pts) * nf_lot + (nf_ce_hedge + nf_pe_hedge) * 0.4 * nf_lot
    bn_worst_loss = (bn_ce_sl_pts + bn_pe_sl_pts) * bn_lot + (bn_ce_hedge + bn_pe_hedge) * 0.4 * bn_lot
    print(f"\nWORST CASE WHIPSAW LOSS (Both SLs hit):")
    print(f"  NIFTY Max Loss: -Rs {nf_worst_loss:,.2f} (-{nf_worst_loss/nf_margin*100:.2f}% ROI)")
    print(f"  BANKNIFTY Max Loss: -Rs {bn_worst_loss:,.2f} (-{bn_worst_loss/bn_margin*100:.2f}% ROI)")
    print(f"  Combined Max Loss: -Rs {nf_worst_loss+bn_worst_loss:,.2f} (-{(nf_worst_loss+bn_worst_loss)/(nf_margin+bn_margin)*100:.2f}% ROI)")

if __name__ == '__main__':
    calculate_strangle_thresholds()
