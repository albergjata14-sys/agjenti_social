"""Regjistruesi i rrjedhës së parave në MEXC: çdo minutë ruan blerjet/shitjet aktive, librin e urdhrave dhe
kontratat e hapura, që pas disa javësh të provohet nëse paralajmërojnë lëvizjen e çmimit.

MEXC nuk jep histori për këto të dhëna, prandaj ato mblidhen nga momenti që niset roboti. Puna bëhet në një
fill (thread) në sfond: tregtitë e fundit lexohen çdo pak sekonda (100 tregtitë e fundit mbulojnë rreth 15–20
sekonda), ndërsa libri dhe kontratat e hapura një herë në minutë. Çdo rresht i `flow_file` është një minutë.
"""
import json
import threading
import time
from pathlib import Path

from . import futures

BANDS = (0.1, 0.5, 1.0)      # % nga çmimi i mesëm për shumat e librit të urdhrave
BIG_USDT = 100_000           # tregti "e madhe" (lojtarë të mëdhenj)


def book(symbol: str) -> dict:
    """Vlera në USDT e urdhrave të blerjes dhe shitjes brenda 0.1%, 0.5% dhe 1% nga çmimi."""
    d = futures._get(f"depth/{futures.contract(symbol)}", limit=1000)
    size = futures.contract_size(symbol)
    bids = [(float(p), float(q)) for p, q, *_ in d["bids"]]
    asks = [(float(p), float(q)) for p, q, *_ in d["asks"]]
    mid = (bids[0][0] + asks[0][0]) / 2
    out = {"mid": mid}
    for b in BANDS:
        lo, hi = mid * (1 - b / 100), mid * (1 + b / 100)
        out[f"bid_{b:g}"] = round(sum(p * q * size for p, q in bids if p >= lo))
        out[f"ask_{b:g}"] = round(sum(p * q * size for p, q in asks if p <= hi))
    return out


class Minute:
    """Mbledh tregtitë aktive (taker) të një minute, pa i numëruar dy herë."""

    def __init__(self):
        self.seen = set()
        self.reset_counts()

    def reset_counts(self):
        self.buy = self.sell = self.big_buy = self.big_sell = 0.0
        self.trades = 0

    def add(self, deals: list, size: float) -> None:
        for t in deals:
            tid = t.get("i") or f"{t['t']}-{t['p']}-{t['v']}"
            if tid in self.seen:
                continue
            self.seen.add(tid)
            usdt = float(t["p"]) * float(t["v"]) * size
            buy = int(t.get("T", 0)) == 1
            self.trades += 1
            if buy:
                self.buy += usdt
                self.big_buy += usdt if usdt >= BIG_USDT else 0
            else:
                self.sell += usdt
                self.big_sell += usdt if usdt >= BIG_USDT else 0
        if len(self.seen) > 5000:        # mban vetëm identifikimet e fundit
            self.seen = set(list(self.seen)[-2000:])


def record_forever(cfg, symbol: str = "BTC/USDT", stop=None, poll: float = 5.0) -> None:
    """Cikli i regjistrimit (thirret në fill më vete). Gabimet e rrjetit vetëm e shtyjnë minutën."""
    path, acc = Path(cfg.flow_file), Minute()
    size = futures.contract_size(symbol)
    current = int(time.time() // 60)
    while not (stop and stop.is_set()):
        try:
            acc.add(futures._get(f"deals/{futures.contract(symbol)}"), size)
        except Exception:
            pass
        now = int(time.time() // 60)
        if now != current:
            row = {"ts": current * 60, "symbol": symbol, "buy": round(acc.buy), "sell": round(acc.sell),
                   "big_buy": round(acc.big_buy), "big_sell": round(acc.big_sell), "trades": acc.trades}
            try:
                row.update(book(symbol))
                t = futures.ticker(symbol)
                row.update(last=t["last"], funding_pct=t["funding_pct"], oi=t["open_interest_coins"])
            except Exception:
                pass
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            acc.reset_counts()
            current = now
        time.sleep(poll)


def start(cfg, symbol: str = "BTC/USDT"):
    """Nis regjistruesin në sfond (vetëm një herë për proces). Kthen fillin ose None kur është i fikur."""
    if not getattr(cfg, "record_flow", False) or getattr(start, "_thread", None):
        return getattr(start, "_thread", None)
    th = threading.Thread(target=record_forever, args=(cfg, symbol), daemon=True, name="rrjedha")
    th.start()
    start._thread = th
    return th


def load(cfg):
    """Regjistrimet si tabelë (pandas), me indeks kohe UTC dhe kolona të gatshme për analizë."""
    import pandas as pd

    p = Path(cfg.flow_file)
    if not p.exists():
        return pd.DataFrame()
    df = pd.read_json(p, lines=True)
    df.index = pd.to_datetime(df.pop("ts"), unit="s", utc=True)
    df["delta"] = df["buy"] - df["sell"]                       # blerje aktive − shitje aktive
    df["book_imb_0.5"] = (df["bid_0.5"] - df["ask_0.5"]) / (df["bid_0.5"] + df["ask_0.5"])
    return df


def report(cfg, horizons=(15, 30, 60)) -> str:
    """A paralajmërojnë të dhënat e rrjedhës lëvizjen? Korrelacioni i tyre me ndryshimin e çmimit në minutat
    PAS regjistrimit, dhe ndryshimi mesatar kur blerjet/shitjet aktive janë shumë më të mëdha se zakonisht."""
    df = load(cfg)
    if len(df) < 600:
        return f"Ka vetëm {len(df)} minuta të regjistruara; nevojiten të paktën disa ditë (mirë 3–4 javë)."
    df = df.asfreq("1min")
    px = df["last"].ffill()
    feats = {"blerje−shitje aktive (15 min)": df["delta"].rolling(15, min_periods=10).sum(),
             "tregtitë e mëdha (15 min)": (df["big_buy"] - df["big_sell"]).rolling(15, min_periods=10).sum(),
             "libri 0.5% (blerës−shitës)": df["book_imb_0.5"],
             "kontratat e hapura (ndryshimi 60 min)": df["oi"].pct_change(60)}
    lines = [f"Rrjedha e parave: {len(df.dropna(subset=['last']))} minuta, {df.index[0]:%Y-%m-%d} – {df.index[-1]:%Y-%m-%d}"]
    for h in horizons:
        fut = (px.shift(-h) / px - 1) * 100
        lines.append(f"\nNdryshimi i çmimit në {h} minutat e ardhshme:")
        for name, f in feats.items():
            ok = f.notna() & fut.notna()
            if ok.sum() < 300:
                continue
            corr = f[ok].corr(fut[ok])
            hi, lo = f[ok] > f[ok].quantile(0.9), f[ok] < f[ok].quantile(0.1)
            lines.append(f"  {name:38s} korrelacioni {corr:+.3f} | 10% më të lartat {fut[ok][hi].mean():+.3f}% | "
                         f"10% më të ulëtat {fut[ok][lo].mean():+.3f}% | mesatarja {fut[ok].mean():+.3f}%")
    lines.append("\nKorrelacion mbi ±0.05 dhe diferencë e qëndrueshme mes 10%-ve të lartat dhe të ulëtat = sinjal që ia vlen të provohet.")
    return "\n".join(lines)
