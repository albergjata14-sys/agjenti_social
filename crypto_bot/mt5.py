"""Lidhja me MetaTrader 5 (p.sh. BTCUSD, XAUUSD) me të njëjtën ndërfaqe si platformat e ccxt.

Kërkon Windows me terminalin MT5 të hapur dhe të kyçur në llogari (reale ose demo) dhe
`pip install MetaTrader5`. Roboti tregton pa levë (long, dhe short kur lejohet): vlera e pozicionit nuk e kalon
marzhin e lirë. Stop-loss vendoset edhe në serverin e brokerit.
"""
import math
import os
import time

MAGIC = 20261110  # shenja me të cilën roboti njeh pozicionet e veta
TIMEFRAMES = {"1m": "M1", "5m": "M5", "15m": "M15", "30m": "M30", "1h": "H1", "4h": "H4", "1d": "D1", "1w": "W1"}
SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800}


class MT5Exchange:
    stop_on_order = True  # create_order pranon params["stopLossPrice"]

    def __init__(self, mt5=None):
        if mt5 is None:
            try:
                import MetaTrader5 as mt5
            except ImportError as e:
                raise RuntimeError("MetaTrader 5 kërkon Windows me terminalin MT5 të instaluar dhe "
                                   "`pip install MetaTrader5`") from e
        self.mt5 = mt5
        self._kwargs = {}
        if os.environ.get("MT5_LOGIN"):
            self._kwargs = {"login": int(os.environ["MT5_LOGIN"]), "password": os.environ.get("MT5_PASSWORD", ""),
                            "server": os.environ.get("MT5_SERVER", "")}
        if not mt5.initialize(**self._kwargs):
            raise RuntimeError(f"Nuk u lidh dot me terminalin MT5: {mt5.last_error()}")
        self.reconnects = 0

    def reconnect(self) -> bool:
        """Rilidhje me terminalin, p.sh. pasi MT5 u përditësua ose u rindez: lidhja e vjetër nuk punon më."""
        if hasattr(self.mt5, "shutdown"):
            try:
                self.mt5.shutdown()
            except Exception:
                pass
        ok = bool(self.mt5.initialize(**self._kwargs))
        if ok:
            self.reconnects += 1
            print(f"MT5: u rilidh me terminalin (herë e {self.reconnects})", flush=True)
        return ok

    def _retry(self, call):
        """Thërret `call()`; nëse MT5 kthen None (lidhje e këputur), rilidhet një herë dhe provon sërish."""
        out = call()
        if out is None and self.reconnect():
            out = call()
        return out

    def _positions(self, symbol: str) -> list:
        """Pozicionet në simbol. None nga MT5 do të thotë lidhje e këputur, jo "pa pozicione": gabim, jo listë bosh."""
        out = self._retry(lambda: self.mt5.positions_get(symbol=symbol))
        if out is None:
            raise RuntimeError(f"MT5 nuk ktheu pozicionet për {symbol}: {self.mt5.last_error()}")
        return list(out)

    # --- të dhënat e tregut -------------------------------------------------
    def parse_timeframe(self, timeframe: str) -> int:
        if timeframe not in SECONDS:
            raise ValueError(f"Intervali '{timeframe}' nuk mbështetet në MT5")
        return SECONDS[timeframe]

    def milliseconds(self) -> int:
        return int(time.time() * 1000)

    def _info(self, symbol: str):
        info = self.mt5.symbol_info(symbol)
        if info is None:                    # mungon te Market Watch ose lidhja u këput (MT5 u rindez)
            self.mt5.symbol_select(symbol, True)
            info = self.mt5.symbol_info(symbol)
        if info is None and self.reconnect():
            self.mt5.symbol_select(symbol, True)
            info = self.mt5.symbol_info(symbol)
        if info is None:
            raise ValueError(f"Simboli '{symbol}' nuk gjendet në MT5 (kontrollo emrin te Market Watch)")
        if not info.visible:
            self.mt5.symbol_select(symbol, True)
        return info

    def fetch_closed_candles(self, symbol: str, timeframe: str, limit: int, closed_only: bool = True) -> list:
        """Qirinjtë nga terminali. Pozicioni 1 anashkalon qiririn që është ende i hapur."""
        if timeframe not in TIMEFRAMES:
            raise ValueError(f"Intervali '{timeframe}' nuk mbështetet në MT5")
        self._info(symbol)
        tf = getattr(self.mt5, "TIMEFRAME_" + TIMEFRAMES[timeframe])
        rates = self._retry(lambda: self.mt5.copy_rates_from_pos(symbol, tf, 1 if closed_only else 0, limit))
        if rates is None or len(rates) == 0:
            raise RuntimeError(f"MT5 nuk ktheu qirinj për {symbol}: {self.mt5.last_error()}")
        return [[int(r["time"]) * 1000, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]),
                 float(r["tick_volume"])] for r in rates]

    def fetch_ticker(self, symbol: str) -> dict:
        self._info(symbol)
        t = self._retry(lambda: self.mt5.symbol_info_tick(symbol))
        if t is None:
            raise RuntimeError(f"MT5 nuk ka çmim për {symbol}")
        return {"symbol": symbol, "bid": t.bid, "ask": t.ask, "last": t.last or (t.bid + t.ask) / 2}

    def load_markets(self) -> dict:
        """Simbolet e Market Watch (ato që ke zgjedhur në terminal)."""
        out = {}
        for s in self.mt5.symbols_get() or []:
            if s.visible:
                out[s.name] = {"spot": True, "active": True, "base": s.currency_base, "quote": s.currency_profit}
        return out

    def fetch_tickers(self) -> dict:
        # MT5 nuk jep volum 24-orësh të krahasueshëm: të gjitha simbolet trajtohen njësoj.
        return {name: {"quoteVolume": 1.0} for name in self.load_markets()}

    def server_tz(self, symbol: str) -> str:
        """Zona orare e serverit të brokerit, e nxjerrë nga ora e çmimit të fundit kundrejt orës reale.

        Shumica e brokerëve MT5 përdorin orën e Evropës Lindore (UTC+2 në dimër, +3 në verë), që ndërron
        në të njëjtat data me orën e Mbretërisë së Bashkuar. Nëse tregu është i mbyllur (çmim i vjetër),
        supozohet kjo zonë. Mund të vendoset me dorë me `data_tz` te konfigurimi.
        """
        offset = round((self._retry(lambda: self.mt5.symbol_info_tick(symbol)).time - time.time()) / 3600)
        if offset == 0:
            return "UTC"
        if offset in (2, 3) or abs(offset) > 14:
            return "Europe/Athens"
        return f"Etc/GMT{-offset:+d}"

    # --- llogaria dhe urdhrat -----------------------------------------------
    def account_currency(self) -> str:
        a = self._retry(self.mt5.account_info)
        if a is None:
            raise RuntimeError("MT5 nuk është i kyçur në asnjë llogari (hap terminalin dhe kyçu)")
        return a.currency

    def account_label(self) -> str:
        a = self.mt5.account_info()
        return f"{a.login} në {a.server} ({'DEMO' if a.trade_mode == 0 else 'REALE'}), bilanci {a.balance:.2f} {a.currency}"

    def fetch_balance(self) -> dict:
        a = self._retry(self.mt5.account_info)
        if a is None:
            raise RuntimeError(f"MT5 nuk ktheu llogarinë: {self.mt5.last_error()}")
        return {"free": {a.currency: a.margin_free}, "total": {a.currency: a.equity}}

    def _lots(self, symbol: str, units: float) -> float:
        """Kthen sasinë (njësi të asetit) në lote, të rrumbullakosur poshtë sipas hapit të brokerit."""
        info = self._info(symbol)
        lots = math.floor(units / info.trade_contract_size / info.volume_step + 1e-9) * info.volume_step
        return round(lots, 8) if lots >= info.volume_min else 0.0

    def amount_to_precision(self, symbol: str, amount: float) -> str:
        return repr(self._lots(symbol, amount) * self._info(symbol).trade_contract_size)

    def market(self, symbol: str) -> dict:
        info = self._info(symbol)
        return {"limits": {"amount": {"min": info.volume_min * info.trade_contract_size}, "cost": {"min": 0}}}

    def _filling(self, info):
        m = self.mt5
        if info.filling_mode & 1:
            return m.ORDER_FILLING_FOK
        if info.filling_mode & 2:
            return m.ORDER_FILLING_IOC
        return m.ORDER_FILLING_RETURN

    def create_order(self, symbol, type_, side, amount, price=None, params=None) -> dict:
        """Urdhër market. Me params["reduceOnly"] mbyll pozicionet e robotit në simbol; përndryshe hap
        një pozicion të ri: side "buy" = long, "sell" = short. params["stopLossPrice"] vendos stop në server."""
        m, info, params = self.mt5, self._info(symbol), params or {}
        if type_ != "market":
            raise ValueError("Në MT5 roboti përdor vetëm urdhra market")
        tick = m.symbol_info_tick(symbol)
        request = {"action": m.TRADE_ACTION_DEAL, "symbol": symbol, "deviation": 20, "magic": MAGIC,
                   "comment": "crypto_bot", "type_time": m.ORDER_TIME_GTC, "type_filling": self._filling(info)}
        size = info.trade_contract_size
        if params.get("reduceOnly"):
            mine = [p for p in self._positions(symbol) if p.magic == MAGIC]
            if not mine:  # pozicionin e ka mbyllur tashmë stop-i në server
                px = tick.bid if side == "sell" else tick.ask
                return {"id": None, "filled": amount, "average": px, "cost": amount * px}
            if params.get("partial"):     # TP e pjesshme: mbyll vetëm këtë vëllim nga pozicioni i robotit
                from types import SimpleNamespace

                p = mine[0]
                vol = round(min(self._lots(symbol, params["partial"]), p.volume), 8)
                if vol <= 0 or p.volume - vol < info.volume_min - 1e-9:     # pjesa ose mbetja nën minimumin
                    return {"id": None, "filled": 0.0, "average": None, "cost": 0.0}
                mine = [SimpleNamespace(ticket=p.ticket, type=p.type, volume=vol)]
            results = []
            for p in mine:  # një long mbyllet me shitje në bid, një short me blerje në ask
                is_long = p.type == m.ORDER_TYPE_BUY
                results.append(self._send({**request, "type": m.ORDER_TYPE_SELL if is_long else m.ORDER_TYPE_BUY,
                                           "volume": p.volume, "price": tick.bid if is_long else tick.ask,
                                           "position": p.ticket}))
            lots = sum(r.volume for r in results)
            avg = sum(r.price * r.volume for r in results) / lots
            return {"id": results[-1].order, "filled": lots * size, "average": avg, "cost": lots * size * avg}
        lots = self._lots(symbol, amount)
        if lots <= 0:
            raise ValueError(f"Sasia për {symbol} është nën minimumin e brokerit")
        buy = side == "buy"
        request.update(type=m.ORDER_TYPE_BUY if buy else m.ORDER_TYPE_SELL, volume=lots,
                       price=tick.ask if buy else tick.bid)
        if params.get("stopLossPrice"):
            request["sl"] = round(params["stopLossPrice"], info.digits)
        r = self._send(request)
        return {"id": r.order, "filled": r.volume * size, "average": r.price, "cost": r.volume * size * r.price}

    def set_stop(self, symbol: str, sl: float) -> None:
        """Zhvendos stop-loss-in në server për pozicionet e robotit në simbol (p.sh. kur kalon te hyrja)."""
        m, info = self.mt5, self._info(symbol)
        for p in self._positions(symbol):
            if p.magic == MAGIC:
                self._send({"action": m.TRADE_ACTION_SLTP, "symbol": symbol, "position": p.ticket, "magic": MAGIC,
                            "sl": round(sl, info.digits), "tp": getattr(p, "tp", 0.0) or 0.0})

    def has_position(self, symbol: str) -> bool:
        """A ka ende pozicion të robotit (MAGIC) në simbol."""
        return any(p.magic == MAGIC for p in self._positions(symbol))

    def closed_price(self, symbol: str, since: float = None):
        """Çmimi i mbylljes së fundit në server (stop-loss, ose mbyllje me dorë) për simbolin, ose None.

        Përdoret kur pozicioni i robotit u mbyll pa dijeninë e tij (p.sh. laptopi ishte i fikur)."""
        if not hasattr(self.mt5, "history_deals_get"):
            return None
        now = time.time()
        start = (since or now - 7 * 86400) - 86400        # koha e serverit mund të jetë disa orë përpara
        try:
            deals = self.mt5.history_deals_get(int(start), int(now + 86400), group=f"*{symbol}*")
        except Exception:
            return None
        outs = [d for d in deals or [] if getattr(d, "symbol", symbol) == symbol and getattr(d, "entry", 0) in (1, 3)]
        if not outs:
            return None
        mine = [d for d in outs if getattr(d, "magic", 0) == MAGIC] or outs
        return float(max(mine, key=lambda d: d.time).price)

    def _send(self, request):
        r = self.mt5.order_send(request)
        if r is None or r.retcode != self.mt5.TRADE_RETCODE_DONE:
            detail = f"{r.retcode} {r.comment}" if r is not None else self.mt5.last_error()
            raise RuntimeError(f"MT5 e refuzoi urdhrin për {request['symbol']}: {detail}")
        return r
