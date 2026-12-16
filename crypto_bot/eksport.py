"""Eksporton historikun e qirinjve nga terminali MT5 në skedarë CSV (vetëm lexim, asnjë urdhër).

Përdorimi (në Windows, me MT5 të hapur; nuk e prek robotin që punon):
    .venv\\Scripts\\python -m crypto_bot.eksport XAUUSD BTCUSD EURUSD --tf 30m --qirinj 60000

Skedarët shkojnë te `te_dhena_mt5/<SIMBOLI>_<tf>.csv.gz` me kolonat time (ms, ora e serverit), open, high, low,
close, volume. Nëse terminali jep më pak qirinj, rrit "Max bars in chart" te Tools → Options → Charts.
"""
import argparse
import gzip
from pathlib import Path


def export(ex, symbol: str, tf: str, bars: int, out_dir: Path) -> Path:
    rows = []
    for n in (bars, 50000, 30000, 20000, 10000):      # disa terminale kthejnë gabim kur kërkohen shumë qirinj
        if n > bars:
            continue
        try:
            rows = ex.fetch_closed_candles(symbol, tf, n)
            break
        except RuntimeError:
            continue
    if not rows:
        raise RuntimeError(f"MT5 nuk ktheu qirinj për {symbol}")
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"{symbol}_{tf}.csv.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="") as f:
        f.write("time,open,high,low,close,volume\n")
        for r in rows:
            f.write(",".join(str(v) for v in r) + "\n")
    return path


def main(argv=None):
    p = argparse.ArgumentParser(description="Eksporto historikun nga MT5 në CSV")
    p.add_argument("simbolet", nargs="+")
    p.add_argument("--tf", default="30m")
    p.add_argument("--qirinj", type=int, default=60000)
    p.add_argument("--dosja", default="te_dhena_mt5")
    a = p.parse_args(argv)
    from datetime import datetime, timezone

    from .mt5 import MT5Exchange

    ex = MT5Exchange()
    print(f"Llogaria: {ex.account_label()} · ora e serverit: {ex.server_tz(a.simbolet[0])}")
    for sym in a.simbolet:
        try:
            path = export(ex, sym, a.tf, a.qirinj, Path(a.dosja))
        except Exception as e:
            print(f"{sym}: gabim: {e}")
            continue
        import pandas as pd

        d = pd.read_csv(path)
        first, last = (datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%Y-%m-%d") for t in
                       (d["time"].iloc[0], d["time"].iloc[-1]))
        print(f"{sym}: {len(d)} qirinj {a.tf}, {first} → {last} · {path}")


if __name__ == "__main__":
    main()
