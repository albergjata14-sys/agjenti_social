"""Shigjeta e treguesve si te MEXC / TradingView ("Strong Buy" … "Strong Sell") dhe Parabolic SAR.

Vlerësimi: 14 mesatare (SMA dhe EMA 10/20/30/50/100/200, VWMA 20, HMA 9) dhe 11 oshilatorë (RSI, Stochastic, CCI,
ADX, Awesome, Momentum, MACD, Stoch RSI, Williams %R, Bull Bear Power, Ultimate). Secili votë +1 / 0 / −1; rezultati
(mesataret + oshilatorët) / 2 është nga −1 (Strong Sell) te +1 (Strong Buy): > 0.1 Blej, > 0.5 Blej fort.

Vlerësimi i një intervali më të madh se qirinjtë (p.sh. 4 orë mbi qirinj 30-minutësh) njihet te çdo qiri vetëm
pasi qiriri i madh është mbyllur, kështu që nuk përdoret asnjë e dhënë nga e ardhmja.
"""
import numpy as np
import pandas as pd

from .mtf import MINUTES, bar_minutes

RULES = {"5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h", "8h": "8h", "1d": "1D"}


def _ema(x, n):
    return x.ewm(span=n, adjust=False).mean()


def _atr(d, n=14):
    pc = d["close"].shift()
    tr = pd.concat([d["high"] - d["low"], (d["high"] - pc).abs(), (d["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def _rsi(x, n=14):
    dlt = x.diff()
    up = dlt.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-dlt.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def _windows(x, n):
    v = np.asarray(x, float)
    out = np.full((len(v), n), np.nan)
    if len(v) >= n:
        out[n - 1:] = np.lib.stride_tricks.sliding_window_view(v, n)
    return out


def _wma(x, n):
    w = np.arange(1, n + 1)
    return pd.Series(_windows(x, n) @ w / w.sum(), index=x.index)


def _hma(x, n=9):
    return _wma(2 * _wma(x, n // 2) - _wma(x, n), int(np.sqrt(n)))


def _vote(buy, sell):
    return np.where(buy, 1, np.where(sell, -1, 0))


def rating(d: pd.DataFrame) -> pd.Series:
    """Vlerësimi −1..1 për çdo qiri të `d` (open/high/low/close/volume)."""
    c, h, l, v = d["close"], d["high"], d["low"], d["volume"]
    ma = []
    for n in (10, 20, 30, 50, 100, 200):
        ma += [c.rolling(n).mean(), _ema(c, n)]
    ma.append((c * v).rolling(20).sum() / v.rolling(20).sum())
    ma.append(_hma(c, 9))
    ma_score = sum(np.sign(c - m).fillna(0) for m in ma) / len(ma)
    o = []
    r = _rsi(c)
    o.append(_vote((r < 30) & (r > r.shift()), (r > 70) & (r < r.shift())))
    k = (100 * (c - l.rolling(14).min()) / (h.rolling(14).max() - l.rolling(14).min())).rolling(3).mean()
    dk = k.rolling(3).mean()
    o.append(_vote((k < 20) & (k > dk), (k > 80) & (k < dk)))
    tp = (h + l + c) / 3
    win = _windows(tp, 20)
    mad = pd.Series(np.abs(win - win.mean(axis=1, keepdims=True)).mean(axis=1), index=d.index)
    cci = (tp - tp.rolling(20).mean()) / (0.015 * mad)
    o.append(_vote((cci < -100) & (cci > cci.shift()), (cci > 100) & (cci < cci.shift())))
    up, dn, a = h.diff(), -l.diff(), _atr(d)
    pdi = 100 * pd.Series(np.where((up > dn) & (up > 0), up, 0), index=d.index).ewm(alpha=1 / 14, adjust=False).mean() / a
    mdi = 100 * pd.Series(np.where((dn > up) & (dn > 0), dn, 0), index=d.index).ewm(alpha=1 / 14, adjust=False).mean() / a
    adx = (100 * (pdi - mdi).abs() / (pdi + mdi)).ewm(alpha=1 / 14, adjust=False).mean()
    rising = (adx > 20) & (adx > adx.shift())
    o.append(_vote(rising & (pdi > mdi), rising & (pdi < mdi)))
    mid = (h + l) / 2
    ao = mid.rolling(5).mean() - mid.rolling(34).mean()
    o.append(_vote((ao > 0) & (ao > ao.shift()), (ao < 0) & (ao < ao.shift())))
    mom = c - c.shift(10)
    o.append(_vote(mom > mom.shift(), mom < mom.shift()))
    macd = _ema(c, 12) - _ema(c, 26)
    sig = _ema(macd, 9)
    o.append(_vote(macd > sig, macd < sig))
    sr = (r - r.rolling(14).min()) / (r.rolling(14).max() - r.rolling(14).min()) * 100
    sk = sr.rolling(3).mean()
    sd = sk.rolling(3).mean()
    o.append(_vote((sk < 20) & (sk > sd), (sk > 80) & (sk < sd)))
    wr = -100 * (h.rolling(14).max() - c) / (h.rolling(14).max() - l.rolling(14).min())
    o.append(_vote((wr < -80) & (wr > wr.shift()), (wr > -20) & (wr < wr.shift())))
    e13 = _ema(c, 13)
    bbp = (h - e13) + (l - e13)
    o.append(_vote((e13 > e13.shift()) & (bbp < 0) & (bbp > bbp.shift()), (e13 < e13.shift()) & (bbp > 0) & (bbp < bbp.shift())))
    pc = c.shift()
    bp = c - np.minimum(l, pc)
    tr = np.maximum(h, pc) - np.minimum(l, pc)
    uo = 100 * (4 * bp.rolling(7).sum() / tr.rolling(7).sum() + 2 * bp.rolling(14).sum() / tr.rolling(14).sum()
                + bp.rolling(28).sum() / tr.rolling(28).sum()) / 7
    o.append(_vote(uo > 70, uo < 30))
    osc_score = pd.Series(np.sum(o, axis=0) / len(o), index=d.index)
    return ((ma_score + osc_score) / 2).fillna(0)


def resample(base: pd.DataFrame, tf: str) -> pd.DataFrame:
    return base.resample(RULES[tf], label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()


def known_on(base: pd.DataFrame, series: pd.Series, tf: str, fill=0.0) -> pd.Series:
    """Vlera e një qiriri të madh (`tf`) te qirinjtë bazë, vetëm pasi ai qiri i madh është mbyllur."""
    step = bar_minutes(base)
    out = series.copy()
    out.index = out.index + pd.Timedelta(minutes=MINUTES[tf]) - pd.Timedelta(minutes=step)
    return out.reindex(base.index, method="ffill").fillna(fill)


def rating_on(base: pd.DataFrame, tf: str) -> pd.Series:
    """Vlerësimi i intervalit `tf` për çdo qiri bazë (pa parë të ardhmen)."""
    if MINUTES[tf] <= bar_minutes(base):
        return rating(base)
    return known_on(base, rating(resample(base, tf)), tf)


def psar(d: pd.DataFrame, af0: float = 0.02, afmax: float = 0.2) -> np.ndarray:
    """Parabolic SAR: +1 kur çmimi është mbi SAR (ngritje), −1 kur është nën të."""
    h, l = d["high"].to_numpy(float), d["low"].to_numpy(float)
    n = len(h)
    out = np.zeros(n)
    if not n:
        return out
    up, ep, sar, af = True, h[0], l[0], af0
    for i in range(1, n):
        sar = sar + af * (ep - sar)
        if up:
            sar = min(sar, l[i - 1], l[i - 2] if i > 1 else l[i - 1])
            if l[i] < sar:
                up, sar, ep, af = False, ep, l[i], af0
            elif h[i] > ep:
                ep, af = h[i], min(af + af0, afmax)
        else:
            sar = max(sar, h[i - 1], h[i - 2] if i > 1 else h[i - 1])
            if h[i] > sar:
                up, sar, ep, af = True, ep, h[i], af0
            elif l[i] < ep:
                ep, af = l[i], min(af + af0, afmax)
        out[i] = 1 if up else -1
    return out


def label(v: float) -> str:
    return ("Blej fort" if v > 0.5 else "Blej" if v > 0.1 else "Shit fort" if v < -0.5 else "Shit" if v < -0.1
            else "Neutral")


def higher_trend(c: pd.Series, base: float, minutes: int, n: int) -> pd.Series:
    """Trendi i një intervali më të madh mbi qirinjtë bazë: EMA `n` e shtrirë sa intervali, çmimi në anën e saj
    dhe mesatarja në drejtim (+1 / −1 / 0)."""
    k = max(1, int(round(minutes / base)))
    e = _ema(c, int(n * k))
    slope = e - e.shift(k)
    return pd.Series(np.where((c > e) & (slope > 0), 1, np.where((c < e) & (slope < 0), -1, 0)), index=c.index)


def signals(s: pd.DataFrame, cfg) -> dict:
    """Kolonat buy/sell/short/cover për strategjitë e shigjetës:

    - "shigjeta" (A): shigjeta e `gauge_trend_tf` (4h) jep drejtimin; hyrja kur shigjeta e qirinjve (30m) tërhiqet
      kundër dhe rikthehet (−0.3 → mbi −0.3 për long). Dalje me sinjalin e kundërt.
    - "masar" (B): mesataret 5 > 10 > 30 > 60, Parabolic SAR kthehet në të njëjtin drejtim dhe trendi 4h pajtohet.
    - "fuqia" (C): të gjitha intervalet e `gauge_align` "Blej fort" (ose "Shit fort") në të njëjtin moment.
    """
    c, base = s["close"], bar_minutes(s)
    zero = pd.Series(False, index=s.index)
    out = {}
    if cfg.strategy == "shigjeta":
        trend, now = rating_on(s, cfg.gauge_trend_tf), rating(s)
        prev, th = now.shift().fillna(0), cfg.gauge_pullback
        out["gauge_trend"] = trend
        out["buy"] = (trend > cfg.gauge_trend_min) & (prev < -th) & (now >= -th)
        out["short"] = (trend < -cfg.gauge_trend_min) & (prev > th) & (now <= th)
        out["sell"], out["cover"] = out["short"].copy(), out["buy"].copy()
    elif cfg.strategy == "masar":
        m5, m10, m30, m60 = (_ema(c, n) for n in (5, 10, 30, 60))
        sar = pd.Series(psar(s), index=s.index)
        prev = sar.shift().fillna(0)
        t4 = higher_trend(c, base, MINUTES[cfg.gauge_trend_tf], cfg.mtf_ema)
        out["gauge_trend"] = t4.astype(float)
        out["buy"] = (m5 > m10) & (m10 > m30) & (m30 > m60) & (sar > 0) & (prev < 0) & (t4 > 0)
        out["short"] = (m5 < m10) & (m10 < m30) & (m30 < m60) & (sar < 0) & (prev > 0) & (t4 < 0)
        out["sell"], out["cover"] = out["short"].copy(), out["buy"].copy()
    else:                                   # "fuqia"
        tfs = [x.strip() for x in cfg.gauge_align.split(",") if x.strip()]
        r = {tf: rating_on(s, tf) for tf in tfs}
        long_ok = np.all([r[tf] > cfg.gauge_strong for tf in tfs], axis=0)
        short_ok = np.all([r[tf] < -cfg.gauge_strong for tf in tfs], axis=0)
        state = pd.Series(np.where(long_ok, 1, np.where(short_ok, -1, 0)), index=s.index)
        born = state != state.shift().fillna(0)
        out["gauge_trend"] = pd.concat(r.values(), axis=1).mean(axis=1)
        out["buy"], out["short"] = born & (state == 1), born & (state == -1)
        out["sell"], out["cover"] = zero, zero.copy()     # dalja vetëm me stop-in ose objektivin
    out["momentum"] = out["gauge_trend"] * 100           # forca për renditje (pozitive = lart)
    return out


def exit_hit(cfg, p: dict, value) -> bool:
    """A duhet mbyllur pozicioni `p` sepse shigjeta e `gauge_exit_tf` u kthye kundër pasi fitimi arriti `gauge_exit_r`?"""
    if not cfg.gauge_exit_r or value is None or np.isnan(value):
        return False
    side = p.get("side", 1)
    r0 = p.get("r0") or abs(p["entry"] - p["sl"])
    best = p.get("best", p.get("high", p["entry"]))
    return bool(r0) and (best - p["entry"]) * side >= cfg.gauge_exit_r * r0 and value * side < -cfg.gauge_exit_level
