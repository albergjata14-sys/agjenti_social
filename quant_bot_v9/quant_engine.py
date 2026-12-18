import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime

import ccxt
import numpy as np
import pandas as pd

from risk_engine_v8 import RiskEngineV8


class QuantEngine:
    def __init__(self, symbol="BTC/USDT:USDT", timeframe="15m", db_path="bot_memory.db"):
        self.symbol = symbol
        self.timeframe = timeframe
        self.db_path = db_path
        self.exchange = ccxt.mexc({
            "enableRateLimit": True,
            "options": {"defaultType": "swap"},
        })

        self.rsi2_buy = 30
        self.rsi2_sell = 70
        self.analyst_status = "Gati (Asymmetric Trend-Following v8.0)"
        self.mtf_summary = "24h:-- | 8h:-- | 4h:-- | 1h:--"
        self.risk_engine = RiskEngineV8()
        # v9: parametrat e hyrjes mbeten fiks. Optimizimi i RSI2 mbi 1000 orët e fundit me horizont 20 qirinjsh
        # nuk tregoi përmirësim në testin historik (RSI2 20/80 doli më keq se 30/70).
        self.auto_tune = False

        self.init_db()

    def init_db(self):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            c = conn.cursor()
            c.execute("""CREATE TABLE IF NOT EXISTS state (
                            id INTEGER PRIMARY KEY,
                            balance REAL, total_pnl REAL, wins INTEGER, losses INTEGER,
                            rsi_buy INTEGER, rsi_sell INTEGER, wick_ratio REAL,
                            tp_pct REAL, sl_pct REAL
                        )""")
            c.execute("""CREATE TABLE IF NOT EXISTS trades (
                            id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, side TEXT,
                            entry REAL, exit_price REAL, pnl REAL, result TEXT
                        )""")
            c.execute("""CREATE TABLE IF NOT EXISTS active_position (
                            id INTEGER PRIMARY KEY CHECK (id = 1),
                            payload TEXT NOT NULL
                        )""")
            c.execute("SELECT COUNT(*) FROM state")
            if c.fetchone()[0] == 0:
                c.execute(
                    "INSERT INTO state VALUES (1, 100.0, 0.0, 0, 0, 30, 70, 0.55, 0.25, 0.35)"
                )

    def get_wallet_state(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            row = conn.execute(
                "SELECT balance, total_pnl, wins, losses FROM state WHERE id=1"
            ).fetchone()
        return row if row else (100.0, 0.0, 0, 0)

    def save_active_position(self, position):
        payload = json.dumps(position)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                """INSERT OR REPLACE INTO active_position (id, payload)
                   VALUES (1, ?)""",
                (payload,),
            )

    def get_active_position(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            row = conn.execute(
                "SELECT payload FROM active_position WHERE id=1"
            ).fetchone()
        return json.loads(row[0]) if row else None

    def clear_active_position(self):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("DELETE FROM active_position WHERE id=1")

    def record_trade(
        self, side, entry, exit_price, pnl, result, clear_active_position=False
    ):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            c = conn.cursor()
            c.execute(
                "SELECT balance, total_pnl, wins, losses FROM state WHERE id=1"
            )
            row = c.fetchone()
            if row is None:
                raise RuntimeError("SQLite demo wallet state row is missing.")
            balance, total_pnl, wins, losses = row
            balance += pnl
            total_pnl += pnl
            if result == "WIN":
                wins += 1
            elif result == "LOSS":
                losses += 1
            c.execute(
                "UPDATE state SET balance=?, total_pnl=?, wins=?, losses=? WHERE id=1",
                (balance, total_pnl, wins, losses),
            )
            c.execute(
                """INSERT INTO trades (time, side, entry, exit_price, pnl, result)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    side,
                    entry,
                    exit_price,
                    pnl,
                    result,
                ),
            )
            if clear_active_position:
                c.execute("DELETE FROM active_position WHERE id=1")
        return balance, total_pnl, wins, losses

    def get_performance_metrics(self):
        balance, total_pnl, _, _ = self.get_wallet_state()
        with closing(sqlite3.connect(self.db_path)) as conn:
            rows = conn.execute(
                "SELECT pnl, result FROM trades ORDER BY id"
            ).fetchall()
        starting_equity = balance - total_pnl
        if starting_equity <= 0:
            starting_equity = 100.0
        return self._calculate_performance_metrics(rows, starting_equity)

    @staticmethod
    def _calculate_performance_metrics(trades, starting_equity):
        wins = [pnl for pnl, result in trades if result == "WIN"]
        losses = [pnl for pnl, result in trades if result == "LOSS"]
        gross_profit = sum(pnl for pnl in wins if pnl > 0)
        gross_loss = abs(sum(pnl for pnl in losses if pnl < 0))
        avg_win = sum(wins) / len(wins) if wins else 0.0
        avg_loss = abs(sum(losses) / len(losses)) if losses else 0.0

        equity = starting_equity
        peak = equity
        max_drawdown = 0.0
        for pnl, _ in trades:
            equity += pnl
            peak = max(peak, equity)
            if peak > 0:
                max_drawdown = max(max_drawdown, (peak - equity) / peak * 100.0)

        return {
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "pnl_ratio": avg_win / avg_loss if avg_loss else None,
            "profit_factor": gross_profit / gross_loss if gross_loss else None,
            "max_drawdown_pct": max_drawdown,
        }

    def fetch_multi_horizon_matrix(self):
        scores = {}
        bull_total = 0
        tfs = [("1d", "24h"), ("8h", "8h"), ("4h", "4h"), ("1h", "1h")]
        for tf_code, label in tfs:
            try:
                ohlcv = self.exchange.fetch_ohlcv(
                    self.symbol, timeframe=tf_code, limit=35
                )
                if len(ohlcv) < 20:
                    scores[label] = "NEUT"
                    continue
                d = pd.DataFrame(ohlcv, columns=["t", "o", "h", "l", "c", "v"])
                ema20 = d["c"].ewm(span=20, adjust=False).mean().iloc[-1]
                price = d["c"].iloc[-1]
                if price >= ema20:
                    scores[label] = "BULL"
                    bull_total += 1
                else:
                    scores[label] = "BEAR"
            except Exception:
                scores[label] = "NEUT"

        self.mtf_summary = " | ".join(f"{key}:{value}" for key, value in scores.items())
        if bull_total >= 3:
            return "BULLISH", bull_total * 25
        bear_total = sum(value == "BEAR" for value in scores.values())
        if bear_total >= 3:
            return "BEARISH", bear_total * 25
        return "NEUTRAL", 50

    def prepare_indicators(self, df):
        df = df.copy()
        df["MA5"] = df["close"].ewm(span=5, adjust=False).mean()
        df["MA10"] = df["close"].ewm(span=10, adjust=False).mean()
        df["MA20"] = df["close"].ewm(span=20, adjust=False).mean()
        df["MA30"] = df["close"].ewm(span=30, adjust=False).mean()
        df["MA60"] = df["close"].ewm(span=60, adjust=False).mean()

        delta = df["close"].diff()
        gain14 = delta.where(delta > 0, 0.0).rolling(14).mean()
        loss14 = (-delta.where(delta < 0, 0.0)).rolling(14).mean()
        df["RSI"] = 100 - (100 / (1 + gain14 / (loss14 + 1e-9)))
        gain2 = delta.where(delta > 0, 0.0).rolling(2).mean()
        loss2 = (-delta.where(delta < 0, 0.0)).rolling(2).mean()
        df["RSI2"] = 100 - (100 / (1 + gain2 / (loss2 + 1e-9)))

        df["BB_MID"] = df["close"].rolling(20).mean()
        df["BB_STD"] = df["close"].rolling(20).std()
        df["BB_UPPER"] = df["BB_MID"] + 2.0 * df["BB_STD"]
        df["BB_LOWER"] = df["BB_MID"] - 2.0 * df["BB_STD"]

        hl = df["high"] - df["low"]
        hc = (df["high"] - df["close"].shift()).abs()
        lc = (df["low"] - df["close"].shift()).abs()
        tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
        df["ATR"] = tr.rolling(14).mean()

        typical_price = (df["high"] + df["low"] + df["close"]) / 3.0
        df["VWAP"] = (
            (typical_price * df["volume"]).rolling(20).sum()
            / (df["volume"].rolling(20).sum() + 1e-9)
        )
        df["PREV_HIGH_15"] = df["high"].shift(1).rolling(15).max()
        df["PREV_LOW_15"] = df["low"].shift(1).rolling(15).min()
        candle_range = (df["high"] - df["low"]).replace(0, 1e-9)
        df["IBS"] = (df["close"] - df["low"]) / candle_range
        df["RVOL"] = df["volume"] / (df["volume"].rolling(20).mean() + 1e-9)
        df["body"] = (df["close"] - df["open"]).abs()
        df["upper_wick"] = df["high"] - df[["open", "close"]].max(axis=1)
        df["lower_wick"] = df[["open", "close"]].min(axis=1) - df["low"]
        return df

    @staticmethod
    def _pullback_signal(row, r2_buy, r2_sell):
        long_signal = (
            row["MA20"] > row["MA60"]
            and row["low"] <= row["MA20"]
            and row["close"] > row["MA20"]
            and row["RSI2"] <= r2_buy
        )
        short_signal = (
            row["MA20"] < row["MA60"]
            and row["high"] >= row["MA20"]
            and row["close"] < row["MA20"]
            and row["RSI2"] >= r2_sell
        )
        if long_signal:
            return "LONG"
        if short_signal:
            return "SHORT"
        return None

    def simulate_strategy_on_df(self, df, r2_buy, r2_sell):
        equity = 100.0
        trades = []
        index = 60
        while index < len(df) - 1:
            row = df.iloc[index]
            atr = row.get("ATR_1H", row["ATR"])
            if not np.isfinite(atr) or atr <= 0:
                index += 1
                continue
            side = self._pullback_signal(row, r2_buy, r2_sell)
            if side is None:
                index += 1
                continue

            entry = float(row["close"])
            sim_risk_engine = RiskEngineV8(leverage=15)
            plan = sim_risk_engine.build_trade_plan(
                side, entry, float(atr), equity
            )
            if plan is None:
                index += 1
                continue
            stop = plan.stop_loss
            stopped_out = False
            exit_price = float(df.iloc[min(index + 20, len(df) - 1)]["close"])
            exit_index = min(index + 20, len(df) - 1)

            for future_index in range(index + 1, min(index + 21, len(df))):
                future = df.iloc[future_index]
                if side == "LONG":
                    if future["low"] <= stop:
                        exit_price = stop
                        exit_index = future_index
                        stopped_out = True
                        break
                    if plan.take_profit and future["high"] >= plan.take_profit:
                        exit_price = plan.take_profit
                        exit_index = future_index
                        break
                    favorable_price = float(future["high"])
                else:
                    if future["high"] >= stop:
                        exit_price = stop
                        exit_index = future_index
                        stopped_out = True
                        break
                    if plan.take_profit and future["low"] <= plan.take_profit:
                        exit_price = plan.take_profit
                        exit_index = future_index
                        break
                    favorable_price = float(future["low"])

                sim_risk_engine.update_trailing_stop(plan, favorable_price)
                stop = plan.stop_loss
                if side == "LONG" and future["low"] <= stop:
                    exit_price = stop
                    exit_index = future_index
                    stopped_out = True
                    break
                if side == "SHORT" and future["high"] >= stop:
                    exit_price = stop
                    exit_index = future_index
                    stopped_out = True
                    break

            pnl = sim_risk_engine.calculate_net_pnl(plan, exit_price)
            result = "WIN" if pnl > 0 else "LOSS"
            trades.append((pnl, result))
            equity += pnl
            index = exit_index + (4 if stopped_out else 1)

        wins = [pnl for pnl, result in trades if result == "WIN"]
        losses = [pnl for pnl, result in trades if result == "LOSS"]
        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        avg_win = sum(wins) / len(wins) if wins else 0.0
        avg_loss = abs(sum(losses) / len(losses)) if losses else 0.0
        return {
            "trades": len(trades),
            "wins": len(wins),
            "losses": len(losses),
            "net_pnl": sum(pnl for pnl, _ in trades),
            "profit_factor": gross_profit / gross_loss if gross_loss else None,
            "pnl_ratio": avg_win / avg_loss if avg_loss else None,
        }

    def run_autonomous_analyst_loop(self, stop_event):
        while not stop_event.is_set():
            if not self.auto_tune:
                self.analyst_status = (
                    f"Parametrat fiks v9 (RSI2 {self.rsi2_buy}/{self.rsi2_sell}) | "
                    "BE pas 2R, shkallë 4R→2R 6R→4R 8R→6R, dalje me trendin"
                )
                stop_event.wait(120)
                continue
            try:
                self.analyst_status = (
                    "Duke optimizuar Profit Factor dhe PNL Ratio (target >2.5:1)..."
                )
                ohlcv = self.exchange.fetch_ohlcv(
                    self.symbol, timeframe="1h", limit=1000
                )
                df = pd.DataFrame(
                    ohlcv,
                    columns=["timestamp", "open", "high", "low", "close", "volume"],
                )
                df = self.prepare_indicators(df)
                df["ATR_1H"] = df["ATR"]
                df = df.dropna().reset_index(drop=True)

                candidates = []
                for r2_buy in (20, 30, 40):
                    result = self.simulate_strategy_on_df(
                        df, r2_buy, 100 - r2_buy
                    )
                    if (
                        result["trades"] >= 6
                        and result["profit_factor"] is not None
                        and result["pnl_ratio"] is not None
                        and result["pnl_ratio"] > 2.5
                    ):
                        candidates.append((result["profit_factor"], result["pnl_ratio"], r2_buy, result))

                if candidates:
                    _, _, self.rsi2_buy, best = max(
                        candidates, key=lambda candidate: (candidate[0], candidate[1])
                    )
                    self.rsi2_sell = 100 - self.rsi2_buy
                    self.analyst_status = (
                        f"Aktiv: PF {best['profit_factor']:.2f} | "
                        f"PNL Ratio {best['pnl_ratio']:.2f}:1 | "
                        f"{best['wins']}W/{best['losses']}L"
                    )
                else:
                    self.analyst_status = (
                        "Target PF/PNL Ratio >2.5:1 nuk u arrit; "
                        "ruhen parametrat v8.0"
                    )
            except Exception as exc:
                self.analyst_status = f"Gabim analisti: {str(exc)[:60]}"

            for _ in range(120):
                if stop_event.is_set():
                    break
                time.sleep(1)

    def _fetch_hourly_atr(self):
        ohlcv = self.exchange.fetch_ohlcv(
            self.symbol, timeframe="1h", limit=100
        )
        hourly = pd.DataFrame(
            ohlcv,
            columns=["timestamp", "open", "high", "low", "close", "volume"],
        )
        hourly = self.prepare_indicators(hourly).dropna(subset=["ATR"])
        if hourly.empty:
            raise ValueError("Insufficient 1h candles to calculate ATR.")
        return float(hourly.iloc[-1]["ATR"])

    def get_live_analysis(self, leverage=15, base_margin=1.0, tp_pct=None, sl_pct=None):
        try:
            _ = (base_margin, tp_pct, sl_pct)
            if self.timeframe not in ("15m", "1h"):
                raise ValueError("Execution timeframe must be 15m or 1h.")
            if leverage <= 0:
                raise ValueError("Leverage must be positive.")
            ohlcv = self.exchange.fetch_ohlcv(
                self.symbol, timeframe=self.timeframe, limit=100
            )
            if len(ohlcv) < 60:
                raise ValueError("Insufficient execution-timeframe candles.")
            df = pd.DataFrame(
                ohlcv,
                columns=["timestamp", "open", "high", "low", "close", "volume"],
            )
            df = self.prepare_indicators(df)
            last = df.iloc[-1]
            # v9: sinjali lexohet vetëm nga qiriri i MBYLLUR (iloc[-2]); qiriri i fundit është ende i hapur dhe
            # kushti "preku EMA20 dhe u mbyll mbi të" mund të zhduket deri në mbyllje.
            closed = df.iloc[-2]
            price = float(last["close"])
            atr_1h = self._fetch_hourly_atr()
            mtf_bias, mtf_conf = self.fetch_multi_horizon_matrix()
            pullback = self._pullback_signal(closed, self.rsi2_buy, self.rsi2_sell)
            side = pullback if pullback and (
                (pullback == "LONG" and mtf_bias == "BULLISH")
                or (pullback == "SHORT" and mtf_bias == "BEARISH")
            ) else None

            signal = side or "WAIT (NE PRITJE)"
            confidence = "LOW"
            if side:
                aligned = round(mtf_conf / 25)
                confidence = "HIGH" if aligned == 4 else "MEDIUM"
            calc_side = side or ("SHORT" if mtf_bias == "BEARISH" else "LONG")
            balance, _, _, _ = self.get_wallet_state()
            risk_engine = self.risk_engine
            risk_engine.leverage = leverage
            in_cooldown, cooldown_remaining = risk_engine.is_in_cooldown()
            plan = risk_engine.build_trade_plan(
                calc_side, price, atr_1h, balance
            )
            if plan is None and not in_cooldown:
                in_cooldown, cooldown_remaining = risk_engine.is_in_cooldown()
            if plan is None and not in_cooldown:
                raise ValueError("1h ATR or equity is outside the v8 risk limits.")
            if plan is None:
                stop_distance = atr_1h * risk_engine.sl_atr_mult
                target_distance = atr_1h * risk_engine.tp_atr_mult
                stop_price = (
                    price - stop_distance
                    if calc_side == "LONG"
                    else price + stop_distance
                )
                target_price = (
                    price + target_distance
                    if calc_side == "LONG"
                    else price - target_distance
                ) if target_distance else 0.0
                signal = f"WAIT (COOLDOWN {cooldown_remaining}s)"
                side = None
                confidence = "LOW"
                margin_rec = 0.0
                notional = 0.0
                size_btc = 0.0
            else:
                stop_price = plan.stop_loss
                target_price = plan.take_profit
                margin_rec = plan.margin_usdt if side else 0.0
                notional = plan.notional_usdt
                size_btc = plan.qty_btc

            reason = (
                f"[{self.mtf_summary}] RSI2:{closed['RSI2']:.1f} | "
                f"Pullback:{'YES' if pullback else 'NO'} | ATR 1h:{atr_1h:.1f}$"
            )
            if side:
                reason = (
                    f"{side} [EMA20 retest/reclaim + RSI2 pullback] | "
                    f"{self.mtf_summary} | ATR 1h:{atr_1h:.1f}$"
                )

            liq_price = (
                price * (1 + 0.92 / leverage)
                if calc_side == "SHORT"
                else price * (1 - 0.92 / leverage)
            )
            df["ATR_1H"] = atr_1h
            return {
                "status": "OK",
                "time": datetime.now().strftime("%H:%M:%S"),
                "candle_timestamp": int(last["timestamp"]),
                "signal_timestamp": int(closed["timestamp"]),
                "mtf_bias": mtf_bias,
                "price": price,
                "ma5": round(float(last["MA5"]), 1),
                "ma10": round(float(last["MA10"]), 1),
                "ma20": round(float(last["MA20"]), 1),
                "ma30": round(float(last["MA30"]), 1),
                "ma60": round(float(last["MA60"]), 1),
                "rsi": round(float(last["RSI"]), 1),
                "rsi2": round(float(closed["RSI2"]), 1),
                "vwap": round(float(last["VWAP"]), 1),
                "atr": round(atr_1h, 1),
                "atr_1h": atr_1h,
                "upper_wick": round(float(last["upper_wick"]), 1),
                "lower_wick": round(float(last["lower_wick"]), 1),
                "bull_prob": mtf_conf if mtf_bias == "BULLISH" else 100 - mtf_conf,
                "bear_prob": mtf_conf if mtf_bias == "BEARISH" else 100 - mtf_conf,
                "signal": signal,
                "calc_side": calc_side,
                "confidence": confidence,
                "margin_rec": round(margin_rec, 2),
                "notional": notional,
                "size_btc": size_btc,
                "tp_price": round(target_price, 1),
                "sl_price": round(stop_price, 1),
                "cooldown": in_cooldown,
                "cooldown_remaining": cooldown_remaining,
                "liq_price": round(liq_price, 1),
                "reason": reason,
                "df": df.tail(35).reset_index(drop=True),
            }
        except Exception as exc:
            return {"status": "ERROR", "message": str(exc)}
