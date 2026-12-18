import customtkinter as ctk
import sqlite3
import sys
import threading
import time
import winsound
import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from quant_engine import QuantEngine
from risk_engine_v8 import TradePlan
from telegram_notifier import TelegramNotifier

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

class QuantDesktopApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("MEXC BTCUSDT - Quant Bot v8.0 Asymmetric Trend-Following Demo")
        self.geometry("1240x800")
        self.engine = QuantEngine(timeframe="15m")
        self.telegram = TelegramNotifier()
        self.running = False
        self.active_trade = None
        self.position_restore_error = None
        self.stop_analyst_event = threading.Event()
        self.last_signal_ts = None      # v9: një hyrje për çdo qiri sinjali

        self.sim_balance, self.total_pnl, self.wins, self.losses = self.engine.get_wallet_state()
        self.setup_ui()
        self.restore_active_position()
        self.update_wallet_ui()

    def play_sound(self, alert_type):
        try:
            if alert_type == "ENTRY": winsound.Beep(1000, 250); winsound.Beep(1400, 350)
            elif alert_type == "TP": winsound.Beep(1200, 200); winsound.Beep(1600, 200); winsound.Beep(2000, 400)
            elif alert_type == "SL": winsound.Beep(500, 600)
        except Exception:
            pass

    def setup_ui(self):
        self.sidebar = ctk.CTkFrame(self, width=280, corner_radius=10)
        self.sidebar.pack(side="left", fill="y", padx=10, pady=10)

        ctk.CTkLabel(self.sidebar, text="🏛️ TREND-FOLLOWING v8.0", font=("Arial", 17, "bold")).pack(pady=10)

        ctk.CTkLabel(self.sidebar, text="Timeframe Ekzekutimi:").pack(anchor="w", padx=15)
        self.tf_menu = ctk.CTkOptionMenu(self.sidebar, values=["15m", "1h"])
        self.tf_menu.set("15m")
        self.tf_menu.pack(padx=15, pady=4, fill="x")

        ctk.CTkLabel(self.sidebar, text="Leva (Isolated):").pack(anchor="w", padx=15)
        self.lev_entry = ctk.CTkEntry(self.sidebar)
        self.lev_entry.insert(0, "15")
        self.lev_entry.pack(padx=15, pady=4, fill="x")

        ctk.CTkLabel(
            self.sidebar,
            text="Rreziku: 0.75% e balancës (marzhë maks. 20%) | BE pas 2R + shkallë, dalje me trendin",
            wraplength=250,
        ).pack(anchor="w", padx=15, pady=4)

        self.sound_var = ctk.BooleanVar(value=True)
        self.sound_chk = ctk.CTkCheckBox(self.sidebar, text="🔊 Alarm Zanor (Beep)", variable=self.sound_var)
        self.sound_chk.pack(padx=15, pady=6, anchor="w")

        self.start_btn = ctk.CTkButton(self.sidebar, text="▶ NIS ROBOTIN & ANALISTIN", fg_color="#10B981", hover_color="#059669", font=("Arial", 13, "bold"), command=self.toggle_bot)
        self.start_btn.pack(padx=15, pady=8, fill="x")

        self.analyst_lbl = ctk.CTkLabel(self.sidebar, text="🤖 Analisti AI: Gati", font=("Arial", 11, "bold"), text_color="#FBBF24", wraplength=250)
        self.analyst_lbl.pack(pady=4, padx=10)

        self.wallet_frame = ctk.CTkFrame(self.sidebar, fg_color="#0F172A", corner_radius=8)
        self.wallet_frame.pack(padx=12, pady=6, fill="x")

        ctk.CTkLabel(self.wallet_frame, text="💾 MEMORIA SQLITE", font=("Arial", 12, "bold"), text_color="#38BDF8").pack(pady=(6, 2))
        self.bal_lbl = ctk.CTkLabel(self.wallet_frame, text="Balanca: 100.00 USDT", font=("Arial", 13, "bold"))
        self.bal_lbl.pack(pady=2)
        self.pnl_lbl = ctk.CTkLabel(self.wallet_frame, text="PNL Neto (pas fee): +0.00 USDT", font=("Arial", 12), text_color="#4ADE80")
        self.pnl_lbl.pack(pady=2)
        self.stats_lbl = ctk.CTkLabel(
            self.wallet_frame,
            text="Fitore / Humbje (WR %): --\nPNL Ratio: -- | Profit Factor: --\nMax Drawdown: --",
            font=("Arial", 10),
            wraplength=255,
            justify="left",
        )
        self.stats_lbl.pack(padx=8, pady=(2, 8), anchor="w")

        self.sim_btn = ctk.CTkButton(self.sidebar, text="⚡ TESTO HYRJE MANUALE", fg_color="#3B82F6", hover_color="#2563EB", font=("Arial", 12, "bold"), command=self.force_sim_trade)
        self.sim_btn.pack(padx=15, pady=5, fill="x")
        self.telegram_test_btn = ctk.CTkButton(
            self.sidebar,
            text="📩 TESTO TELEGRAM",
            command=self.test_telegram,
        )
        self.telegram_test_btn.pack(padx=15, pady=5, fill="x")

        self.main_frame = ctk.CTkFrame(self, corner_radius=10)
        self.main_frame.pack(side="right", fill="both", expand=True, padx=10, pady=10)

        self.price_label = ctk.CTkLabel(self.main_frame, text="BTCUSDT: ---.-- $", font=("Arial", 24, "bold"))
        self.price_label.pack(pady=(8, 2))

        self.signal_label = ctk.CTkLabel(self.main_frame, text="SINJALI: NE PRITJE", font=("Arial", 17, "bold"), text_color="#FBBF24")
        self.signal_label.pack(pady=2)

        self.fig = Figure(figsize=(8.6, 3.7), dpi=100)
        self.fig.patch.set_facecolor('#1e1e1e')
        self.ax = self.fig.add_subplot(111)
        self.ax.set_facecolor('#121212')

        self.canvas = FigureCanvasTkAgg(self.fig, master=self.main_frame)
        self.canvas.get_tk_widget().pack(fill="x", padx=15, pady=5)

        self.pos_frame = ctk.CTkFrame(self.main_frame, fg_color="#1E293B")
        self.pos_frame.pack(fill="x", padx=15, pady=4)
        self.pos_lbl = ctk.CTkLabel(self.pos_frame, text="POZICIONI AKTIV: Asnjë pozicion i hapur", font=("Arial", 13, "bold"), text_color="#94A3B8")
        self.pos_lbl.pack(pady=6)

        self.log_box = ctk.CTkTextbox(self.main_frame, height=150, font=("Consolas", 11))
        self.log_box.pack(fill="both", expand=True, padx=15, pady=6)
        self.log("[*] Motori v8.0 u ngarkua: ATR 1h, risk asimetrik, komisione dhe smart trailing.")

    def log(self, msg):
        self.log_box.insert("end", f"{msg}\n")
        self.log_box.see("end")

    def test_telegram(self):
        try:
            self.telegram.load_config()
        except (OSError, ValueError) as error:
            self.log(f"[GABIM TELEGRAM CONFIG]: {error}")
            return

        if not self.telegram.is_ready():
            if self.telegram.enabled:
                self.log("[!] Telegram test: plotëso bot_token dhe chat_id në telegram_config.json.")
            else:
                self.log("[!] Telegram është çaktivizuar në telegram_config.json.")
            return

        threading.Thread(
            target=self._send_telegram_test_message,
            daemon=True,
        ).start()

    def _send_telegram_test_message(self):
        message = "⚡ MEXC Quant Bot v8.0 u lidh me sukses me Telegram!"
        if self.telegram._send_sync(message):
            log_message = "[+] Mesazhi testues u dërgua me sukses në Telegram."
        else:
            log_message = f"[GABIM TELEGRAM]: {self.telegram.last_error}"
        self.after(0, self.log, log_message)

    def _notify_telegram(self, notifier_method, *args):
        try:
            notifier_method(*args)
        except (OSError, ValueError) as error:
            self.log(f"[GABIM TELEGRAM CONFIG]: {error}")

    def toggle_bot(self):
        if not self.running:
            if self.position_restore_error:
                self.log(
                    "[GABIM]: Pozicioni i ruajtur nuk mund të rikthehet; "
                    "roboti nuk do të niset që të mos hapë pozicion të dyfishtë."
                )
                return
            self.running = True
            self.stop_analyst_event.clear()
            self.start_btn.configure(text="⏹ NDALO ROBOTIN", fg_color="#EF4444", hover_color="#DC2626")
            threading.Thread(target=self.bot_loop, daemon=True).start()
            threading.Thread(target=self.engine.run_autonomous_analyst_loop, args=(self.stop_analyst_event,), daemon=True).start()
            self.log("[+] Roboti dhe Analisti Institucional (24h/8h/4h/1h/15m) u nisën!")
        else:
            self.running = False
            self.stop_analyst_event.set()
            self.start_btn.configure(text="▶ NIS ROBOTIN & ANALISTIN", fg_color="#10B981", hover_color="#059669")
            self.log("[!] Roboti u ndalua.")

    def _active_position_payload(self, trade):
        plan = trade["plan"]
        risk_engine = trade["risk_engine"]
        return {
            "side": trade["side"],
            "entry": trade["entry"],
            "tp": trade["tp"],
            "sl": trade["sl"],
            "margin": trade["margin"],
            "notional": trade["notional"],
            "lev": trade["lev"],
            "size_btc": trade["size_btc"],
            "atr_1h": trade["atr_1h"],
            "entry_candle_timestamp": trade["entry_candle_timestamp"],
            "plan": {
                "side": plan.side,
                "entry_price": plan.entry_price,
                "stop_loss": plan.stop_loss,
                "take_profit": plan.take_profit,
                "notional_usdt": plan.notional_usdt,
                "margin_usdt": plan.margin_usdt,
                "qty_btc": plan.qty_btc,
                "atr_1h": plan.atr_1h,
                "breakeven_triggered": plan.breakeven_triggered,
                "trailing_active": plan.trailing_active,
                "peak_price": plan.peak_price,
                "risk_distance": plan.risk_distance,
            },
            "risk_engine": {
                "risk_per_trade_pct": risk_engine.risk_per_trade_pct,
                "leverage": risk_engine.leverage,
                "sl_atr_mult": risk_engine.sl_atr_mult,
                "tp_atr_mult": risk_engine.tp_atr_mult,
                "be_trigger_r": risk_engine.be_trigger_r,
                "lock_steps": [list(step) for step in risk_engine.lock_steps],
                "trail_trigger_atr": risk_engine.trail_trigger_atr,
                "trail_dist_atr": risk_engine.trail_dist_atr,
                "round_trip_fee_pct": risk_engine.round_trip_fee_pct,
                "cooldown_until": risk_engine.cooldown_until,
            },
        }

    def restore_active_position(self):
        try:
            saved = self.engine.get_active_position()
            if saved is None:
                return
            risk_engine = self.engine.risk_engine
            # v9: rikthehet vetëm cooldown-i; parametrat e rinj të rrezikut nuk mbishkruhen nga pozicioni i vjetër.
            risk_engine.cooldown_until = saved["risk_engine"].get("cooldown_until", 0.0)
            plan = TradePlan(**saved["plan"])
            self.active_trade = {
                key: saved[key]
                for key in (
                    "side", "entry", "tp", "sl", "margin", "notional",
                    "lev", "size_btc", "atr_1h", "entry_candle_timestamp",
                )
            }
            self.active_trade["plan"] = plan
            self.active_trade["risk_engine"] = risk_engine
            self.pos_lbl.configure(
                text=f"⚡ [{plan.side} {saved['lev']}x] Entry:{plan.entry_price:.1f} | "
                     f"TP:{plan.take_profit or 'trendi'} | SL:{plan.stop_loss:.1f} "
                     "(pozicion i rikthyer)",
                text_color="#38BDF8",
            )
            self.log(
                f"[+] Pozicioni {plan.side} u rikthye nga memoria: "
                f"Entry {plan.entry_price} | TP {plan.take_profit} | SL {plan.stop_loss}."
            )
        except (KeyError, TypeError, ValueError) as error:
            self.position_restore_error = error
            self.log(f"[GABIM]: Pozicioni i ruajtur është i pavlefshëm: {error}")

    def force_sim_trade(self):
        if self.active_trade is not None:
            self.log("[!] Ke tashmë një pozicion aktiv!")
            return
        try:
            lev = int(self.lev_entry.get())
            d = self.engine.get_live_analysis(leverage=lev, base_margin=1.0)
            if d["status"] == "OK":
                self.open_virtual_position(
                    d["calc_side"], d["price"], d["tp_price"], d["sl_price"],
                    d["margin_rec"], lev, "Testim Manual v8.0",
                    d["atr_1h"], d["candle_timestamp"],
                )
        except Exception as e:
            self.log(f"[GABIM]: {e}")

    def open_virtual_position(self, side, entry, tp, sl, margin, lev, reason, atr_1h, candle_timestamp):
        _ = (tp, sl, margin)
        if self.position_restore_error:
            self.log("[!] Hyrja u bllokua: memoria e pozicionit nuk u rikthye saktë.")
            return False
        if self.active_trade is not None:
            return False
        risk_engine = self.engine.risk_engine
        risk_engine.leverage = lev
        in_cooldown, remaining = risk_engine.is_in_cooldown()
        if in_cooldown:
            self.log(f"[!] Hyrja u bllokua: cooldown aktiv edhe {remaining}s.")
            return False
        plan = risk_engine.build_trade_plan(
            side, entry, atr_1h, self.sim_balance
        )
        if plan is None:
            self.log(
                "[!] Hyrja u bllokua: balanca, ATR 1h ose distanca nga likuidimi "
                "nuk plotëson kufijtë e riskut."
            )
            return False
        trade = {
            "side": plan.side, "entry": plan.entry_price,
            "tp": plan.take_profit, "sl": plan.stop_loss,
            "margin": plan.margin_usdt, "notional": plan.notional_usdt,
            "lev": lev, "size_btc": plan.qty_btc, "atr_1h": atr_1h,
            "plan": plan, "risk_engine": risk_engine,
            "entry_candle_timestamp": candle_timestamp,
        }
        try:
            self.engine.save_active_position(self._active_position_payload(trade))
        except sqlite3.Error as error:
            self.log(f"[GABIM MEMORIE]: Pozicioni nuk u hap sepse nuk u ruajt: {error}")
            return False
        self.active_trade = trade
        if self.sound_var.get(): threading.Thread(target=self.play_sound, args=("ENTRY",), daemon=True).start()
        self.log(
            f"🚀 [HYRJE {side}] Entry: {plan.entry_price} | TP: {plan.take_profit} | "
            f"SL: {plan.stop_loss} | Marzhë: {plan.margin_usdt:.2f} USDT | {reason}"
        )
        self._notify_telegram(
            self.telegram.notify_entry,
            plan.side,
            plan.entry_price,
            plan.take_profit,
            plan.stop_loss,
            plan.margin_usdt,
            lev,
            reason,
        )
        return True

    def manage_virtual_position(self, price, bar_high, bar_low, candle_timestamp, mtf_bias=None):
        if not self.active_trade: return
        t = self.active_trade
        plan = t["plan"]
        if candle_timestamp <= t["entry_candle_timestamp"]:
            bar_high = price
            bar_low = price

        if t["side"] == "LONG":
            hit_sl = bar_low <= plan.stop_loss
            hit_tp = bool(plan.take_profit) and bar_high >= plan.take_profit
            favorable_price = bar_high
        else:
            hit_sl = bar_high >= plan.stop_loss
            hit_tp = bool(plan.take_profit) and bar_low <= plan.take_profit
            favorable_price = bar_low

        live_net_pnl = t["risk_engine"].calculate_net_pnl(
            plan, price
        )
        roi_pct = (live_net_pnl / t["margin"]) * 100 if t["margin"] else 0
        color = "#4ADE80" if live_net_pnl >= 0 else "#F87171"

        if hit_sl:
            self._close_virtual_position(plan.stop_loss, "STOP")
            return
        if hit_tp:
            self._close_virtual_position(plan.take_profit, "TP")
            return
        # v9: dalje kur shumica e intervaleve (3 nga 4) kthehen kundër pozicionit.
        if (t["side"] == "LONG" and mtf_bias == "BEARISH") or (t["side"] == "SHORT" and mtf_bias == "BULLISH"):
            self._close_virtual_position(price, "TREND")
            return

        was_breakeven = plan.breakeven_triggered
        was_trailing = plan.trailing_active
        t["risk_engine"].update_trailing_stop(plan, favorable_price)
        t["sl"] = plan.stop_loss
        try:
            self.engine.save_active_position(self._active_position_payload(t))
        except sqlite3.Error as error:
            self.log(f"[GABIM MEMORIE]: Nivelet e pozicionit nuk u ruajtën: {error}")
        if plan.breakeven_triggered and not was_breakeven:
            self.log(f"🛡️ [TRUE BREAKEVEN]: SL në {plan.stop_loss:.1f} (+fee buffer)")
            self._notify_telegram(
                self.telegram.notify_protection,
                "BREAKEVEN",
                plan.side,
                plan.stop_loss,
                price,
            )
        if plan.trailing_active and not was_trailing:
            self.log(f"📈 [KYÇJA ME SHKALLË AKTIVE]: SL në {plan.stop_loss:.1f}")
            self._notify_telegram(
                self.telegram.notify_protection,
                "TRAILING",
                plan.side,
                plan.stop_loss,
                price,
            )

        trailing_hit = (
            bar_low <= plan.stop_loss
            if t["side"] == "LONG"
            else bar_high >= plan.stop_loss
        )
        if trailing_hit:
            self._close_virtual_position(plan.stop_loss, "STOP")
            return

        tags = (" | BE" if plan.breakeven_triggered else "") + (
            " | TRAIL" if plan.trailing_active else ""
        )
        self.pos_lbl.configure(
            text=f"⚡ [{t['side']} {t['lev']}x{tags}] Entry:{t['entry']:.1f} | "
                 f"TP:{plan.take_profit or 'trendi'} | SL:{plan.stop_loss:.1f} | "
                 f"Net PNL: {live_net_pnl:+.4f}$ "
                 f"({roi_pct:+.1f}%)",
            text_color=color,
        )

    def _close_virtual_position(self, exit_price, close_type):
        trade = self.active_trade
        if trade is None:
            return
        net_pnl = trade["risk_engine"].calculate_net_pnl(
            trade["plan"], exit_price
        )
        result = "WIN" if net_pnl > 0 else "LOSS"
        try:
            self.sim_balance, self.total_pnl, self.wins, self.losses = self.engine.record_trade(
                trade["side"], trade["entry"], exit_price, net_pnl, result,
                clear_active_position=True,
            )
        except sqlite3.Error as error:
            self.log(f"[GABIM MEMORIE]: Mbyllja nuk u ruajt; pozicioni mbetet aktiv: {error}")
            return
        if close_type == "STOP":
            trade["risk_engine"].trigger_cooldown(self.engine.timeframe)
        self._notify_telegram(
            self.telegram.notify_close,
            trade["side"],
            result,
            trade["entry"],
            exit_price,
            net_pnl,
            self.sim_balance,
        )
        sound = "TP" if result == "WIN" else "SL"
        if self.sound_var.get():
            threading.Thread(target=self.play_sound, args=(sound,), daemon=True).start()
        label = {"TP": "TAKE PROFIT", "TREND": "DALJE: TRENDI U KTHYE"}.get(close_type, "STOP LOSS / STOP I KYÇUR")
        self.log(
            f"🛑 [{label} ({result})] Net: {net_pnl:+.4f} USDT | "
            f"Balanca: {self.sim_balance:.2f} USDT"
        )
        self.active_trade = None
        self.update_wallet_ui()

    def update_wallet_ui(self):
        self.bal_lbl.configure(text=f"Balanca: {self.sim_balance:.2f} USDT")
        pnl_color = "#4ADE80" if self.total_pnl >= 0 else "#F87171"
        self.pnl_lbl.configure(text=f"PNL Neto (pas fee): {self.total_pnl:+.2f} USDT", text_color=pnl_color)
        tot = self.wins + self.losses
        wr = (self.wins / tot * 100) if tot > 0 else 0.0
        metrics = self.engine.get_performance_metrics()
        ratio = "N/A" if metrics["pnl_ratio"] is None else f"{metrics['pnl_ratio']:.2f}:1"
        factor = "N/A" if metrics["profit_factor"] is None else f"{metrics['profit_factor']:.2f}"
        self.stats_lbl.configure(
            text=f"Fitore / Humbje (WR %): {self.wins} / {self.losses} ({wr:.1f}%)\n"
                 f"PNL Ratio: {ratio} | Profit Factor: {factor}\n"
                 f"Max Drawdown: {metrics['max_drawdown_pct']:.2f}%"
        )

    def update_live_chart(self, df):
        self.ax.clear()
        self.ax.set_facecolor('#121212')
        
        for idx, row in df.iterrows():
            color = '#10B981' if row['close'] >= row['open'] else '#EF4444'
            self.ax.plot([idx, idx], [row['low'], row['high']], color=color, linewidth=1.2)
            body_bottom = min(row['open'], row['close'])
            body_height = max(abs(row['close'] - row['open']), 2.0)
            self.ax.bar(idx, body_height, bottom=body_bottom, width=0.6, color=color, edgecolor=color)

        if 'VWAP' in df.columns:
            self.ax.plot(df.index, df['VWAP'], color='#E879F9', linewidth=1.4, label='VWAP Institucional')
        if 'MA20' in df.columns:
            self.ax.plot(df.index, df['MA20'], color='#FBBF24', linewidth=1.1, linestyle='--', label='EMA20')
        if 'BB_UPPER' in df.columns and 'BB_LOWER' in df.columns:
            self.ax.plot(df.index, df['BB_UPPER'], color='#38BDF8', linewidth=0.8, alpha=0.5, label='Bollinger 2σ')
            self.ax.plot(df.index, df['BB_LOWER'], color='#38BDF8', linewidth=0.8, alpha=0.5)

        if self.active_trade is not None:
            plan = self.active_trade["plan"]
            self.ax.axhline(
                plan.entry_price, color="#FBBF24", linewidth=1.2,
                linestyle="-", label=f"ENTRY {plan.entry_price:.1f}",
            )
            self.ax.axhline(
                plan.stop_loss, color="#EF4444", linewidth=1.2,
                linestyle="--", label=f"STOP LOSS {plan.stop_loss:.1f}",
            )
            if plan.take_profit:
                self.ax.axhline(
                    plan.take_profit, color="#10B981", linewidth=1.2,
                    linestyle="--", label=f"TAKE PROFIT {plan.take_profit:.1f}",
                )

        self.ax.set_title(f"BTC/USDT Live Candlesticks + VWAP ({self.engine.timeframe})", color="white", fontsize=10)
        self.ax.tick_params(colors='white', labelsize=8)
        self.ax.grid(color='#262626', linestyle='--', linewidth=0.5)
        self.ax.legend(loc='upper left', fontsize=8, facecolor='#1e1e1e', edgecolor='none', labelcolor='white')
        self.fig.tight_layout()
        self.canvas.draw()

    def bot_loop(self):
        while self.running:
            try:
                self.engine.timeframe = self.tf_menu.get()
                lev = int(self.lev_entry.get())
                data = self.engine.get_live_analysis(leverage=lev, base_margin=1.0)
                if data["status"] == "OK": 
                    self.after(0, self.update_dashboard, data, lev)
                else:
                    self.after(0, self.log, f"[GABIM API]: {data.get('message')}")
            except Exception as e:
                self.after(0, self.log, f"[GABIM]: {e}")
            time.sleep(10)

    def update_dashboard(self, d, lev):
        self.price_label.configure(text=f"BTCUSDT: {d['price']:,.1f} $ | VWAP: {d['vwap']} | ATR 1h: {d['atr']}$")
        status_txt = getattr(self.engine, "analyst_status", "Aktiv")
        self.analyst_lbl.configure(text=f"🤖 Analisti AI: {status_txt}")
        
        fresh = d.get("signal_timestamp") != self.last_signal_ts
        if d["signal"] == "SHORT":
            self.signal_label.configure(text=f"🔴 SHORT ({d['confidence']}) - TP:{d['tp_price'] or 'trendi'} | SL:{d['sl_price']}", text_color="#EF4444")
            if self.active_trade is None and fresh and self.open_virtual_position(
                    "SHORT", d["price"], d["tp_price"], d["sl_price"],
                    d["margin_rec"], lev, d["reason"], d["atr_1h"], d["candle_timestamp"],
            ):
                self.last_signal_ts = d.get("signal_timestamp")
        elif d["signal"] == "LONG":
            self.signal_label.configure(text=f"🟢 LONG ({d['confidence']}) - TP:{d['tp_price'] or 'trendi'} | SL:{d['sl_price']}", text_color="#10B981")
            if self.active_trade is None and fresh and self.open_virtual_position(
                    "LONG", d["price"], d["tp_price"], d["sl_price"],
                    d["margin_rec"], lev, d["reason"], d["atr_1h"], d["candle_timestamp"],
            ):
                self.last_signal_ts = d.get("signal_timestamp")
        else:
            self.signal_label.configure(text=f"⏳ {d['signal']} (TP:{d['tp_price']} | SL:{d['sl_price']})", text_color="#FBBF24")

        if self.active_trade is not None:
            last = d["df"].iloc[-1]
            self.manage_virtual_position(
                d["price"], float(last["high"]), float(last["low"]), d["candle_timestamp"], d.get("mtf_bias")
            )
        self.update_live_chart(d["df"])
        self.log(f"[{d['time']}] {d['price']} | {d['signal']} | {d['reason']}")

if __name__ == "__main__":
    app = QuantDesktopApp()
    if "--auto" in sys.argv:        # nis robotin vetë (p.sh. nga start_quant.bat kur ndizet kompjuteri)
        app.after(3000, app.toggle_bot)
    app.mainloop()