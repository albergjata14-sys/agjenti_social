import unittest
from unittest.mock import patch

from risk_engine_v8 import RiskEngineV8, TradePlan


class RiskEngineV9Tests(unittest.TestCase):
    def test_build_plan_includes_stop_risk_and_round_trip_fee(self):
        engine = RiskEngineV8(leverage=15, risk_per_trade_pct=0.015, round_trip_fee_pct=0.001, tp_atr_mult=4.0)
        plan = engine.build_trade_plan("LONG", 100, 2, 1000)
        self.assertIsNotNone(plan)
        self.assertAlmostEqual(plan.notional_usdt, 600)
        self.assertAlmostEqual(plan.margin_usdt, 40)
        self.assertAlmostEqual(plan.qty_btc, 6)
        self.assertAlmostEqual(plan.stop_loss, 97.6)
        self.assertAlmostEqual(plan.take_profit, 108)
        stop_loss = (plan.entry_price - plan.stop_loss) * plan.qty_btc
        self.assertAlmostEqual(stop_loss + plan.notional_usdt * engine.round_trip_fee_pct, 15)

    def test_default_v9_has_no_fixed_take_profit_and_half_risk(self):
        engine = RiskEngineV8()
        plan = engine.build_trade_plan("SHORT", 100, 2, 1000)
        self.assertEqual(plan.take_profit, 0.0)
        self.assertAlmostEqual(plan.risk_distance, 2.4)
        loss = (plan.stop_loss - plan.entry_price) * plan.qty_btc + plan.notional_usdt * engine.round_trip_fee_pct
        self.assertAlmostEqual(loss, 7.5)          # 0.75% e 1000

    def test_margin_cap_and_abnormal_or_liquidation_risk_guards(self):
        engine = RiskEngineV8(leverage=15, risk_per_trade_pct=0.015)
        capped = engine.build_trade_plan("LONG", 100, 0.2, 1000)
        self.assertIsNotNone(capped)
        self.assertEqual(capped.notional_usdt, 3000)
        self.assertEqual(capped.margin_usdt, 200)
        self.assertIsNone(engine.build_trade_plan("LONG", 100, 0.1, 1000))
        self.assertIsNone(engine.build_trade_plan("LONG", 100, 5, 1000))
        self.assertIsNone(engine.build_trade_plan("LONG", 0, 1, 1000))
        self.assertIsNone(engine.build_trade_plan("SHORT", 100, 1, 0))

    def test_breakeven_only_after_2r_then_lock_ladder(self):
        engine = RiskEngineV8()
        plan = engine.build_trade_plan("LONG", 1000, 10, 1000)      # 1R = 12
        engine.update_trailing_stop(plan, 1023)                     # +1.9R: asgjë
        self.assertFalse(plan.breakeven_triggered)
        self.assertAlmostEqual(plan.stop_loss, 988)
        engine.update_trailing_stop(plan, 1024)                     # +2R: te hyrja (+kosto)
        self.assertTrue(plan.breakeven_triggered)
        self.assertAlmostEqual(plan.stop_loss, 1000.6)
        engine.update_trailing_stop(plan, 1048)                     # +4R: kyç +2R
        self.assertAlmostEqual(plan.stop_loss, 1024)
        engine.update_trailing_stop(plan, 1010)                     # kthehet: stop-i s'largohet
        self.assertAlmostEqual(plan.stop_loss, 1024)
        engine.update_trailing_stop(plan, 1073)                     # +6.1R: kyç +4R
        self.assertAlmostEqual(plan.stop_loss, 1048)

    def test_short_ladder_moves_only_in_favorable_direction(self):
        engine = RiskEngineV8()
        plan = engine.build_trade_plan("SHORT", 1000, 10, 1000)
        engine.update_trailing_stop(plan, 976)
        self.assertAlmostEqual(plan.stop_loss, 999.4)
        engine.update_trailing_stop(plan, 952)
        self.assertAlmostEqual(plan.stop_loss, 976)
        engine.update_trailing_stop(plan, 990)
        self.assertAlmostEqual(plan.stop_loss, 976)

    def test_old_v8_position_without_risk_distance_still_managed(self):
        engine = RiskEngineV8()
        old = TradePlan(side="SHORT", entry_price=1000, stop_loss=1012, take_profit=960, notional_usdt=100,
                        margin_usdt=10, qty_btc=0.1, atr_1h=10, peak_price=1000)
        engine.update_trailing_stop(old, 950)                       # +4.2R me 1R = 1.2 ATR
        self.assertAlmostEqual(old.stop_loss, 976)

    def test_real_time_cooldown_blocks_trade_plans(self):
        engine = RiskEngineV8()
        with patch("risk_engine_v8.time.time", return_value=100):
            engine.trigger_cooldown("15m")
            self.assertEqual(engine.cooldown_until, 2800)
            self.assertEqual(engine.is_in_cooldown(), (True, 2700))
            self.assertIsNone(engine.build_trade_plan("LONG", 50_000, 100, 1000))
        with patch("risk_engine_v8.time.time", return_value=2800):
            self.assertEqual(engine.is_in_cooldown(), (False, 0))
            self.assertIsNotNone(engine.build_trade_plan("LONG", 50_000, 100, 1000))

    def test_net_pnl_deducts_round_trip_cost(self):
        engine = RiskEngineV8()
        plan = engine.build_trade_plan("LONG", 100, 2, 1000)
        gross = (101 - plan.entry_price) * plan.qty_btc
        self.assertEqual(engine.calculate_net_pnl(plan, 101),
                         round(gross - plan.notional_usdt * engine.round_trip_fee_pct, 4))


if __name__ == "__main__":
    unittest.main()
