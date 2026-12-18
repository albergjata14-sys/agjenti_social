import tempfile
import unittest
from pathlib import Path

import numpy as np

from quant_engine import QuantEngine


class FakeExchange:
    """Çmime në rënie me një tërheqje te EMA20 në qiririn e fundit të MBYLLUR."""
    def fetch_ohlcv(self, symbol, timeframe="15m", limit=100):
        n = limit
        close = np.linspace(60000, 50000, n)
        rows = []
        for i, c in enumerate(close):
            rows.append([i * 900_000, c + 20, c + 60, c - 60, c, 10.0])
        return rows


class QuantEngineV9Tests(unittest.TestCase):
    def test_live_analysis_uses_closed_candle_and_reports_trend(self):
        with tempfile.TemporaryDirectory() as d:
            engine = QuantEngine(db_path=str(Path(d) / "m.db"))
            engine.exchange = FakeExchange()
            out = engine.get_live_analysis()
            self.assertEqual(out["status"], "OK", out.get("message"))
            self.assertEqual(out["mtf_bias"], "BEARISH")
            self.assertEqual(out["signal_timestamp"], out["candle_timestamp"] - 900_000)
            self.assertEqual(out["tp_price"], 0.0)          # pa objektiv fiks: dalje me trendin
            self.assertFalse(engine.auto_tune)


if __name__ == "__main__":
    unittest.main()
