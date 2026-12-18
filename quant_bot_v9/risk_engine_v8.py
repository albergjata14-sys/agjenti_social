"""Motori i rrezikut (v9). Emri i skedarit mbetet risk_engine_v8.py që importet ekzistuese të punojnë.

Ndryshimet nga v8 (pas testit historik në BTC 15m, 1 vit):
- Pa breakeven të hershëm (1.5 ATR) dhe pa trailing 2 ATR: ato i prisnin fitoret te ~0.5–1R ndërsa humbjet
  mbeteshin 1R të plota (PF 0.7–0.8, −53% deri −73% në vit).
- Stop-i kalon te hyrja vetëm pas +2R, pastaj kyçet me shkallë: 4R→+2R, 6R→+4R, 8R→+6R.
- Pa take-profit fiks (tp_atr_mult = 0): pozicioni mbyllet kur trendi kthehet kundër (te app_desktop) ose
  nga stop-i/shkalla. Me këto rregulla testi dha +62% (rënia max 28%) në vend të −53%.
- Kostoja reale e MEXC futures (taker ~0.02% për anë → 0.04% vajtje-ardhje) në vend të 0.10%.
- Rreziku 0.75% për tregti (rënia max rreth gjysma e asaj me 1.5%).
Të gjitha mund të ndryshohen te parametrat e konstruktorit.
"""
import time
from dataclasses import dataclass
from typing import Optional


@dataclass
class TradePlan:
    side: str
    entry_price: float
    stop_loss: float
    take_profit: float          # 0 = pa objektiv fiks (dalje me trendin)
    notional_usdt: float
    margin_usdt: float
    qty_btc: float
    atr_1h: float
    breakeven_triggered: bool = False
    trailing_active: bool = False   # v9: "shkalla e kyçjes është aktive"
    peak_price: float = 0.0
    risk_distance: float = 0.0      # 1R në çmim (largësia fillestare e stop-it)


class RiskEngineV8:
    def __init__(
        self,
        risk_per_trade_pct: float = 0.0075,
        leverage: int = 15,
        sl_atr_mult: float = 1.2,
        tp_atr_mult: float = 0.0,
        be_trigger_r: float = 2.0,
        lock_steps: tuple = ((4.0, 2.0), (6.0, 4.0), (8.0, 6.0)),
        trail_trigger_atr: float = 0.0,
        trail_dist_atr: float = 1.6,
        round_trip_fee_pct: float = 0.0004,
    ):
        self.risk_per_trade_pct = risk_per_trade_pct
        self.leverage = leverage
        self.sl_atr_mult = sl_atr_mult
        self.tp_atr_mult = tp_atr_mult
        self.be_trigger_r = be_trigger_r
        self.lock_steps = tuple(tuple(s) for s in lock_steps)
        self.trail_trigger_atr = trail_trigger_atr     # 0 = trailing i fikur
        self.trail_dist_atr = trail_dist_atr
        self.round_trip_fee_pct = round_trip_fee_pct
        self.cooldown_until: float = 0.0

    def trigger_cooldown(self, timeframe: str, candles: int = 3):
        tf_seconds = {
            "5m": 300,
            "15m": 900,
            "1h": 3600,
            "4h": 14400,
        }.get(timeframe, 900)
        self.cooldown_until = time.time() + (tf_seconds * candles)

    def is_in_cooldown(self) -> tuple[bool, int]:
        remaining = int(self.cooldown_until - time.time())
        return (remaining > 0, max(0, remaining))

    def build_trade_plan(
        self, side: str, entry_price: float, atr_1h: float, equity: float
    ) -> Optional[TradePlan]:
        if entry_price <= 0 or atr_1h <= 0 or equity <= 0:
            return None

        in_cd, _ = self.is_in_cooldown()
        if in_cd:
            return None

        sl_distance = atr_1h * self.sl_atr_mult
        tp_distance = atr_1h * self.tp_atr_mult
        sl_pct = sl_distance / entry_price

        max_safe_sl_pct = 0.75 / self.leverage
        if sl_pct <= 0.0015 or sl_pct >= max_safe_sl_pct:
            return None

        risk_usd = equity * self.risk_per_trade_pct
        notional_usdt = risk_usd / (sl_pct + self.round_trip_fee_pct)

        max_notional = (equity * 0.20) * self.leverage
        notional_usdt = min(notional_usdt, max_notional)
        margin_usdt = notional_usdt / self.leverage
        qty_btc = notional_usdt / entry_price

        if side == "LONG":
            sl = entry_price - sl_distance
            tp = entry_price + tp_distance if tp_distance else 0.0
        else:
            sl = entry_price + sl_distance
            tp = entry_price - tp_distance if tp_distance else 0.0

        return TradePlan(
            side=side,
            entry_price=entry_price,
            stop_loss=round(sl, 2),
            take_profit=round(tp, 2),
            notional_usdt=round(notional_usdt, 2),
            margin_usdt=round(margin_usdt, 2),
            qty_btc=round(qty_btc, 6),
            atr_1h=atr_1h,
            peak_price=entry_price,
            risk_distance=sl_distance,
        )

    def update_trailing_stop(self, plan: TradePlan, current_price: float) -> TradePlan:
        """Afron stop-in sipas fitimit më të mirë të arritur. Stop-i vetëm afrohet, kurrë s'largohet."""
        side = 1 if plan.side == "LONG" else -1
        if side > 0:
            plan.peak_price = max(plan.peak_price, current_price)
        else:
            plan.peak_price = min(plan.peak_price, current_price) if plan.peak_price else current_price
        r = plan.risk_distance or plan.atr_1h * self.sl_atr_mult      # pozicione të vjetra pa risk_distance
        move = (plan.peak_price - plan.entry_price) * side

        def tighten(price):
            price = round(price, 2)
            if (price - plan.stop_loss) * side > 0:
                plan.stop_loss = price

        if self.be_trigger_r and not plan.breakeven_triggered and move >= self.be_trigger_r * r:
            tighten(plan.entry_price * (1 + side * (self.round_trip_fee_pct + 0.0002)))
            plan.breakeven_triggered = True
        for reach, lock in self.lock_steps:
            if move >= reach * r:
                tighten(plan.entry_price + side * lock * r)
                plan.trailing_active = True
        if self.trail_trigger_atr and move >= plan.atr_1h * self.trail_trigger_atr:
            tighten(plan.peak_price - side * plan.atr_1h * self.trail_dist_atr)
            plan.trailing_active = True
        return plan

    def calculate_net_pnl(self, plan: TradePlan, exit_price: float) -> float:
        if plan.side == "LONG":
            gross_pnl = (exit_price - plan.entry_price) * plan.qty_btc
        else:
            gross_pnl = (plan.entry_price - exit_price) * plan.qty_btc

        fees_usdt = plan.notional_usdt * self.round_trip_fee_pct
        return round(gross_pnl - fees_usdt, 4)
