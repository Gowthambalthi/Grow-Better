"""
research/costs/cost_model.py

Institutional Fee & Slippage Cost Engine for NSE India Equities.
Calculates exact statutory taxes, broker charges, and liquidity-dependent slippage.
"""

import yaml
import pathlib
import math

class CostModel:
    def __init__(self, config_path=None):
        if config_path is None:
            config_path = pathlib.Path(__file__).parent / "costs.yaml"
        
        with open(config_path, "r") as f:
            self.cfg = yaml.safe_load(f)
            
    def calculate_cost(self, order_value: float, shares: float, side: str, trade_type: str = "delivery", adv_value: float = 50000000.0) -> dict:
        """
        Calculates total cost in INR and basis points for a trade execution.
        
        Parameters:
        - order_value: Total transaction value in INR (shares * price)
        - shares: Number of shares traded
        - side: 'BUY' or 'SELL'
        - trade_type: 'delivery' or 'intraday'
        - adv_value: 30-day Average Daily Volume turnover in INR
        """
        if order_value <= 0:
            return {"total_cost_inr": 0.0, "total_cost_bps": 0.0, "slippage_inr": 0.0, "taxes_inr": 0.0}
            
        side = side.upper()
        trade_type = trade_type.lower()
        
        # 1. Brokerage (0.05% capped at ₹20)
        b_cfg = self.cfg.get("brokerage", {})
        brokerage = min(b_cfg.get("cap_inr", 20.0), order_value * b_cfg.get("percent", 0.0005))
        
        # 2. STT (Securities Transaction Tax)
        stt_cfg = self.cfg.get("stt", {})
        if trade_type == "delivery":
            stt = order_value * (stt_cfg.get("delivery_buy", 0.001) if side == "BUY" else stt_cfg.get("delivery_sell", 0.001))
        else:
            stt = order_value * stt_cfg.get("intraday_sell", 0.00025) if side == "SELL" else 0.0
            
        # 3. Exchange Transaction Charges (0.00345% NSE)
        exch_fee = order_value * self.cfg.get("exchange_txn_charge", 0.0000345)
        
        # 4. SEBI Regulatory Fee (₹10 / Crore = 0.0001%)
        sebi_fee = order_value * self.cfg.get("sebi_fee", 0.000001)
        
        # 5. Stamp Duty (Buy Side Only). Intraday and delivery are DIFFERENT rates: 0.003% intraday
        # vs 0.015% delivery on the buy leg. The single `stamp_duty_buy` key held the delivery rate and
        # was applied to every trade type, over-charging an intraday round trip by 1.2 bps.
        if trade_type == "intraday":
            stamp_rate = self.cfg.get("stamp_duty_buy_intraday", 0.00003)
        else:
            stamp_rate = self.cfg.get("stamp_duty_buy", 0.00015)
        stamp_duty = order_value * stamp_rate if side == "BUY" else 0.0
        
        # 6. GST (18% on Brokerage + Exch Fee + SEBI Fee)
        gst = (brokerage + exch_fee + sebi_fee) * self.cfg.get("gst_rate", 0.18)
        
        # 7. DP Charges (Delivery Sell Only)
        dp_charge = self.cfg.get("dp_charges_sell_inr", 15.93) if (side == "SELL" and trade_type == "delivery") else 0.0
        
        total_taxes = brokerage + stt + exch_fee + sebi_fee + stamp_duty + gst + dp_charge
        
        # 8. Liquidity-Dependent Slippage Model
        # slippage_bps = base_bps + k * (order_value / adv_value) * 10000
        slip_cfg = self.cfg.get("slippage_model", {})
        base_bps = slip_cfg.get("base_bps", 15.0)
        k = slip_cfg.get("market_impact_k", 0.5)
        
        impact_ratio = (order_value / adv_value) if adv_value > 0 else 0.01
        slippage_bps = base_bps + (k * impact_ratio * 10000.0)
        slippage_inr = order_value * (slippage_bps / 10000.0)
        
        total_cost_inr = total_taxes + slippage_inr
        total_cost_bps = (total_cost_inr / order_value) * 10000.0
        
        return {
            "order_value": order_value,
            "brokerage_inr": brokerage,
            "stt_inr": stt,
            "exch_fee_inr": exch_fee,
            "sebi_fee_inr": sebi_fee,
            "stamp_duty_inr": stamp_duty,
            "gst_inr": gst,
            "dp_charge_inr": dp_charge,
            "taxes_inr": total_taxes,
            "slippage_bps": slippage_bps,
            "slippage_inr": slippage_inr,
            "total_cost_inr": total_cost_inr,
            "total_cost_bps": total_cost_bps
        }

if __name__ == "__main__":
    cm = CostModel()
    res = cm.calculate_cost(order_value=100000.0, shares=100, side="BUY", trade_type="delivery", adv_value=50000000.0)
    print("Sample Buy Order Cost (Rs. 1,00,000 Delivery):")
    for k, v in res.items():
        print(f"  {k}: {v:.2f}" if isinstance(v, float) else f"  {k}: {v}")
