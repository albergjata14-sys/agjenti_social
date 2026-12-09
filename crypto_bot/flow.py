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


def features(df):
    """Treguesit e rrjedhës që provohen, për çdo minutë (vetëm me të dhëna deri në atë minutë)."""
    return {"blerje−shitje aktive (15 min)": df["delta"].rolling(15, min_periods=10).sum(),
            "tregtitë e mëdha (15 min)": (df["big_buy"] - df["big_sell"]).rolling(15, min_periods=10).sum(),
            "libri 0.5% (blerës−shitës)": df["book_imb_0.5"],
            "kontratat e hapura (ndryshimi 60 min)": df["oi"].pct_change(60, fill_method=None),
            **({"financimi": df["funding_pct"]} if "funding_pct" in df else {})}


def report(cfg, horizons=(15, 30, 60), fee_pct: float = None) -> str:
    """A paralajmërojnë të dhënat e rrjedhës lëvizjen? Për çdo tregues dhe çdo horizont:

    - korrelacioni me ndryshimin e çmimit në minutat PAS regjistrimit;
    - ndryshimi mesatar kur treguesi është në 10% më të lartat / më të ulëtat (të nxjerra vetëm nga gjysma e
      parë, pa parë të ardhmen) dhe rezultati i një rregulli të thjeshtë "hyr në drejtimin e tij" pas komisionit,
      veç e veç në gjysmën e parë dhe të dytë: një sinjal i vërtetë duhet të fitojë në të dyja.
    """
    import numpy as np
    import pandas as pd

    df = load(cfg)
    if len(df) < 600:
        return f"Ka vetëm {len(df)} minuta të regjistruara; nevojiten të paktën disa ditë (mirë 3–4 javë)."
    fee = 2 * (cfg.fee_pct if fee_pct is None else fee_pct)          # hyrje + dalje, në %
    df = df.asfreq("1min")
    px = df["last"].ffill()
    feats = features(df)
    mid = df.index[len(df) // 2]
    lines = [f"Rrjedha e parave: {len(df.dropna(subset=['last']))} minuta, {df.index[0]:%Y-%m-%d} – {df.index[-1]:%Y-%m-%d}",
             f"Komisioni hyrje+dalje: {fee:.2f}%. Gjysma e parë deri {mid:%Y-%m-%d %H:%M}."]
    verdicts = []
    for h in horizons:
        fut = (px.shift(-h) / px - 1) * 100
        lines.append(f"\nNdryshimi i çmimit në {h} minutat e ardhshme (mesatarja {fut.mean():+.3f}%):")
        for name, f in feats.items():
            ok = f.notna() & fut.notna()
            if ok.sum() < 300 or f[ok].nunique() < 3:
                continue
            first = ok & (df.index < mid)
            hi_q, lo_q = f[first].quantile(0.9), f[first].quantile(0.1)
            corr = f[ok].corr(fut[ok])
            res = []
            for part in (first, ok & (df.index >= mid)):
                hi, lo = part & (f > hi_q), part & (f < lo_q)
                # Hyrje vetëm një herë në `h` minuta (pa mbivendosje), në drejtimin e treguesit.
                sig = (hi.astype(int) - lo.astype(int)).to_numpy()
                r, taken, nxt = fut.to_numpy(), [], 0
                for i in np.flatnonzero(sig):
                    if i >= nxt:
                        taken.append(sig[i] * r[i] - fee)
                        nxt = i + h
                trades = pd.Series(taken, dtype=float)
                res.append((fut[hi].mean(), fut[lo].mean(), len(trades), trades.mean() if len(trades) else np.nan))
            lines.append(f"  {name:38s} korr. {corr:+.3f} | lart {res[0][0]:+.3f}/{res[1][0]:+.3f}% | "
                         f"poshtë {res[0][1]:+.3f}/{res[1][1]:+.3f}% | rregulli pas komisionit "
                         f"{res[0][3]:+.3f}% ({res[0][2]}) / {res[1][3]:+.3f}% ({res[1][2]})")
            if all(r[2] >= 20 and r[3] > 0 for r in res):
                verdicts.append(f"{name}, {h} min: fiton në të dyja gjysmat ({res[0][3]:+.3f}% dhe {res[1][3]:+.3f}% për tregti)")
    lines.append("\n(lart/poshtë: ndryshimi mesatar pas 10%-ve më të lartat/ulëtat, gjysma e parë / e dytë; "
                 "rregulli: fitimi mesatar për tregti pas komisionit dhe numri i tregtive)")
    lines.append("\nPËRFUNDIMI: " + ("ia vlen të provohet si filtër hyrjeje:\n  - " + "\n  - ".join(verdicts) if verdicts
                                    else "asnjë tregues nuk fiton pas komisionit në të dyja gjysmat; vazhdo regjistrimin."))
    return "\n".join(lines)
