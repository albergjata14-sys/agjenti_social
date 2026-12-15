"""Ekzekutimi i urdhrave: simulim (paper) ose real në platformë, me gjendje të ruajtur në disk."""
import json
import os
import time
from pathlib import Path

from .strategy import exit_prices, position_cost, position_risk, position_value, size_position, tp_hits


class Broker:
    """Mban kapitalin dhe pozicionet. Me `exchange` të dhënë, urdhrat dërgohen realisht."""

    def __init__(self, cfg, exchange=None):
        self.cfg, self.exchange = cfg, exchange
        self.live = exchange is not None
        self.path = Path(cfg.state_file)
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
            if self.state.get("team"):
                raise RuntimeError(f"{self.path} është përmbledhja e ekipit; përdor një state_file tjetër ose nise me --ekip.")
            if self.state.get("live") != self.live:
                raise RuntimeError(f"{self.path} i përket modalitetit tjetër (simulim/real). "
                                   "Përdor një state_file tjetër.")
        else:
            self.state = {"live": self.live, "cash": float(cfg.paper_balance), "positions": {}, "trades": []}

    @property
    def positions(self) -> dict:
        return self.state["positions"]

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def cash(self) -> float:
        if self.live:
            return float(self.exchange.fetch_balance()["free"].get(self.cfg.quote, 0) or 0)
        return self.state["cash"]

    @staticmethod
    def value(pos: dict, price: float) -> float:
        """Vlera e një pozicioni: marzhi + fitimi ose humbja (pa levë: long = sasia × çmimi)."""
        return position_value(pos, price)

    def open_risk(self) -> float:
        """Sa do të humbiste kapitali nëse preken njëkohësisht të gjitha stop-et e hapura."""
        return sum(position_risk(p) for p in self.positions.values())

    def equity(self, prices: dict) -> float:
        if self.live and getattr(self.exchange, "stop_on_order", False):
            # MT5: kapitali i vërtetë i llogarisë (bilanci + fitimi i hapur), pa marzhin e supozuar me `leverage`.
            return float(self.exchange.fetch_balance()["total"].get(self.cfg.quote, 0) or 0)
        return self.cash() + sum(self.value(p, prices.get(s, p["entry"])) for s, p in self.positions.items())

    def buy(self, symbol: str, price: float, equity: float, stop_pct: float = None, side: int = 1,
            stop_price: float = None, take_price: float = None):
        """Hap një pozicion sipas rrezikut të lejuar. Kthen pozicionin ose None nëse s'ka fonde.

        `stop_pct` është largësia e stop-loss nga hyrja në % (parazgjedhur stop_loss_pct).
        `side`: 1 = blerje (long), −1 = shitje short (fitim kur çmimi bie).
        `stop_price` / `take_price`: nivele të sakta nga sinjali (zëvendësojnë përqindjet).
        """
        cfg, fee = self.cfg, self.cfg.fee_pct / 100
        stop_pct = stop_pct or cfg.stop_loss_pct
        levels = exit_prices(cfg, price, stop_pct, side)
        if stop_price:
            levels = (stop_price, take_price)
            stop_pct = abs(price - stop_price) / price * 100
        if symbol in self.positions:
            return None
        sized = size_position(cfg, equity, self.cash(), price, stop_pct, self.open_risk())
        if not sized:
            return None
        cost, qty, margin = sized
        server_stop = getattr(self.exchange, "stop_on_order", False)
        if self.live:
            if side < 0 and not server_stop:
                raise RuntimeError("Shitja short me urdhra realë punon vetëm në MT5 (tregu spot nuk e lejon)")
            qty = float(self.exchange.amount_to_precision(symbol, qty))
            limits = self.exchange.market(symbol).get("limits", {})
            if qty <= 0 or cost < (limits.get("cost", {}).get("min") or 0) or qty < (limits.get("amount", {}).get("min") or 0):
                return None
            # Platformat që e mbështesin (MT5) e vendosin stop-in edhe në server.
            params = {"stopLossPrice": levels[0]} if server_stop else {}
            order = self.exchange.create_order(symbol, "market", "buy" if side > 0 else "sell", qty, None, params)
            order = self._settled(order, symbol)
            qty = float(order.get("filled") or qty)
            price = float(order.get("average") or price)
            cost = float(order.get("cost") or qty * price) / cfg.leverage
            margin = cost
            # Komisioni shpesh mbahet në monedhën e blerë; mos u përpiq të shesësh më shumë se ke.
            fee_info = order.get("fee") or {}
            if fee_info.get("currency") == symbol.split("/")[0]:
                qty -= float(fee_info.get("cost") or 0)
        else:
            self.state["cash"] -= cost
        sl, tp = levels if stop_price else exit_prices(cfg, price, stop_pct, side)
        pos = {"side": side, "qty": qty, "entry": price, "cost": cost, "margin": margin, "high": price,
               "opened": time.time(), "sl": sl, "tp": tp, "r0": abs(price - sl), "qty0": qty}
        self.positions[symbol] = pos
        self.save()
        return pos

    def closed_on_server(self, symbol: str):
        """MT5: nëse pozicioni i robotit nuk ekziston më në llogari (e mbylli stop-i në server ose përdoruesi),
        kthen çmimin e mbylljes që gjendja të përditësohet; përndryshe None."""
        ex = self.exchange
        if not (self.live and hasattr(ex, "has_position")):
            return None
        try:
            if ex.has_position(symbol):
                return None
            px = ex.closed_price(symbol, self.positions[symbol].get("opened"))
            return px if px else float(ex.fetch_ticker(symbol)["last"])
        except Exception as e:      # lidhje e këputur: mos e mbyll gjendjen pa qenë i sigurt
            print(f"Kontrolli i pozicionit në server dështoi për {symbol}: {e}", flush=True)
            return None

    def sell(self, symbol: str, price: float, reason: str, send: bool = True) -> dict:
        """Mbyll pozicionin (long ose short) dhe kthen tregtinë e përfunduar.

        `send=False`: pozicioni është mbyllur tashmë në server; vetëm regjistrohet me `price`."""
        pos, fee = self.positions[symbol], self.cfg.fee_pct / 100
        side = pos.get("side", 1)
        if self.live and not send:
            proceeds = max(self.value(pos, price) - pos["qty"] * price * fee, 0.0)
        elif self.live:
            qty = float(self.exchange.amount_to_precision(symbol, pos["qty"]))
            if getattr(self.exchange, "stop_on_order", False):   # MT5: mbyll pozicionet e robotit në këtë simbol
                order = self.exchange.create_order(symbol, "market", "sell" if side > 0 else "buy", qty, None,
                                                   {"reduceOnly": True})
            else:
                order = self.exchange.create_order(symbol, "market", "sell", qty)
            order = self._settled(order, symbol)
            price = float(order.get("average") or price)
            qty = float(order.get("filled") or qty)
            proceeds = max(self.value({**pos, "qty": qty}, price) - qty * price * fee, 0.0)
        else:
            proceeds = max(self.value(pos, price) - pos["qty"] * price * fee, 0.0)
            self.state["cash"] += proceeds
        got, cost = proceeds + pos.get("got", 0.0), pos["cost"] + pos.get("cost_closed", 0.0)
        trade = {"symbol": symbol, "side": "long" if side > 0 else "short", "entry": pos["entry"], "exit": price,
                 "reason": reason, "pnl": got - cost, "pnl_pct": (got / cost - 1) * 100 if cost else 0.0,
                 "opened": pos.get("opened"), "closed": time.time()}
        if pos.get("partials"):
            trade["partials"] = pos["partials"]
        del self.positions[symbol]
        self.state["trades"].append(trade)
        self.save()
        return trade

    def take_partial(self, symbol: str, price: float) -> list:
        """TP-të e shumëfishta: mbyll pjesët që kanë prekur nivelin e tyre. Kthen [(emri, sasia, çmimi, fitimi)].

        Kur TP-ja e fundit do të mbyllte gjithçka, kthehet (emri, None, çmimi, None): thirrësi e mbyll me `sell`.
        Në MT5 mbyllet vetëm vëllimi i pjesës; stop-i në server kalon te hyrja nga `check_exit`.
        """
        pos, fee, done = self.positions[symbol], self.cfg.fee_pct / 100, []
        for qty, px, name in tp_hits(self.cfg, pos, price, price):
            if qty >= pos["qty"] * 0.9999:
                done.append((name, None, px, None))
                break
            if self.live:
                q = float(self.exchange.amount_to_precision(symbol, qty))
                if q <= 0:                  # pjesa është nën minimumin e brokerit: mbetet në pozicion
                    continue
                params = {"reduceOnly": True, "partial": q} if getattr(self.exchange, "stop_on_order", False) else {}
                order = self._settled(self.exchange.create_order(symbol, "market", "sell" if pos.get("side", 1) > 0
                                                                 else "buy", q, None, params), symbol)
                qty, px = float(order.get("filled") or q), float(order.get("average") or px)
                if qty <= 0:
                    continue
            from .backtest import close_part

            cost_before = pos.get("cost_closed", 0.0)
            got = close_part(pos, qty, px, fee)
            pnl = got - (pos["cost_closed"] - cost_before)
            if not self.live:
                self.state["cash"] += got
            pos.setdefault("partials", []).append({"tp": name, "qty": qty, "price": px, "pnl": pnl, "time": time.time()})
            done.append((name, qty, px, pnl))
        if done:
            self.save()
        return done

    def _settled(self, order: dict, symbol: str) -> dict:
        """Disa platforma nuk kthejnë çmimin e ekzekutimit menjëherë; rilexo urdhrin."""
        if order.get("average") and order.get("filled"):
            return order
        try:
            time.sleep(1)
            return self.exchange.fetch_order(order["id"], symbol)
        except Exception:
            return order

    def check_exit(self, symbol: str, price: float):
        """Kthen arsyen e daljes ('stop-loss' / 'take-profit') ose None; përditëson trailing stop."""
        pos = self.positions[symbol]
        long = pos.get("side", 1) > 0
        if (price <= pos["sl"]) if long else (price >= pos["sl"]):
            return "stop-loss"
        if pos["tp"] and ((price >= pos["tp"]) if long else (price <= pos["tp"])):
            return "take-profit"
        cfg = self.cfg
        if cfg.trailing_stop_pct or cfg.breakeven_r or cfg.lock_steps or cfg.trail_r or cfg.trail_atr:
            # Stop-i afrohet kur çmimi ecën në favor: ndjekës në %, kalim te hyrja pas `breakeven_r` × rrezikun,
            # ose ndjekës `trail_r` × rrezikun fillestar. `high` = çmimi më i mirë i arritur.
            from .strategy import manage_stop

            before = (pos.get("high"), pos["sl"])
            pos.setdefault("r0", abs(pos["entry"] - pos["sl"]))
            pos["best"] = pos.get("high", pos["entry"])
            manage_stop(cfg, pos, price, price)
            pos["high"] = pos.pop("best")
            if (pos["high"], pos["sl"]) != before:
                self.save()
        if self.live and hasattr(self.exchange, "set_stop") and pos.get("server_sl") != pos["sl"]:
            # MT5: stop-i në server ndjek atë të robotit (pas mbushjes së urdhrit dhe kur kalon te hyrja),
            # që pozicioni të mbrohet njësoj edhe kur laptopi është i fikur.
            try:
                self.exchange.set_stop(symbol, pos["sl"])
                pos["server_sl"] = pos["sl"]
                self.save()
            except Exception as e:
                print(f"Stop-i në server nuk u zhvendos për {symbol}: {e}", flush=True)
        return None
