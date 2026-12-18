import json
import sys
import types
import unittest


def _import_app():
    """app_desktop pa dritare: modulet grafike dhe ato të Windows zëvendësohen me bosh."""
    for name in ("customtkinter", "winsound", "telegram_notifier", "matplotlib.backends.backend_tkagg"):
        if name not in sys.modules:
            mod = types.ModuleType(name)
            mod.CTk = object
            mod.set_appearance_mode = mod.set_default_color_theme = lambda *a, **k: None
            mod.TelegramNotifier = object
            mod.FigureCanvasTkAgg = object
            sys.modules[name] = mod
    import app_desktop
    return app_desktop


class PayloadTests(unittest.TestCase):
    def test_active_position_payload_round_trip(self):
        app = _import_app()
        from risk_engine_v8 import RiskEngineV8, TradePlan

        engine = RiskEngineV8()
        plan = engine.build_trade_plan("SHORT", 45000, 500, 100)
        trade = {"side": "SHORT", "entry": 45000, "tp": 0.0, "sl": plan.stop_loss, "margin": plan.margin_usdt,
                 "notional": plan.notional_usdt, "lev": 15, "size_btc": plan.qty_btc, "atr_1h": 500,
                 "entry_candle_timestamp": 1, "plan": plan, "risk_engine": engine}
        payload = json.loads(json.dumps(app.QuantDesktopApp._active_position_payload(None, trade)))
        again = TradePlan(**payload["plan"])
        self.assertAlmostEqual(again.risk_distance, 600)
        self.assertEqual(payload["risk_engine"]["lock_steps"], [[4.0, 2.0], [6.0, 4.0], [8.0, 6.0]])


if __name__ == "__main__":
    unittest.main()
