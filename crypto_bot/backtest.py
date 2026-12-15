"""Testimi i strategjisë mbi të dhëna historike me fitim/humbje në përqindje."""
import numpy as np

from .strategy import (exit_prices, gauge_exit_hit, manage_stop, position_risk, position_value, signal_frame, size_position, stop_distance_pct,
                       tp_hits, warmup)


def close_part(p: dict, qty: float, price: float, fee: float) -> float:
    """Mbyll një pjesë të pozicionit (TP e pjesshme). Kthen paratë që lirohen; pozicioni mbetet me pjesën tjetër."""
    frac = min(qty / p["qty"], 1.0) if p["qty"] else 1.0
    got = max(position_value({**p, "qty": qty, "margin": p.get("margin", p["qty"] * p["entry"]) * frac}, price)
              - qty * price * fee, 0.0)
    p["got"] = p.get("got", 0.0) + got
    p["cost_closed"] = p.get("cost_closed", 0.0) + p["cost"] * frac
    for k in ("qty", "cost", "margin", "risk"):
        if k in p:
            p[k] *= 1 - frac
    return got


def backtest(df, cfg, daily=None) -> dict:
    """Simulon strategjinë qiri pas qiriu. Hyrja bëhet në hapjen e qiririt pasardhës."""
    s = signal_frame(df, cfg, daily)
    atr = s["atr"].to_numpy()
    start_i = warmup(cfg)
    fee = cfg.fee_pct / 100
    cash = start = float(cfg.paper_balance)
    pos = None
    trades, equity = [], []
    o, h, l, c, buy, sell, short, cover = (s[k].to_numpy() for k in
                                           ["open", "high", "low", "close", "buy", "sell", "short", "cover"])
    sig_stop, sig_target = s["stop_price"].to_numpy(float), s["target_price"].to_numpy(float)
    gx = s["gauge_exit"].to_numpy(float) if "gauge_exit" in s else None
    days = s.index.strftime("%Y-%m-%d").to_numpy()
    entries_today, today = 0, None

    def value(price):
        return position_value(pos, price)

    def close(i, price, reason):
        nonlocal cash, pos
        proceeds = max(value(price) - pos["qty"] * price * fee, 0.0)
        cash += proceeds
        got, cost = proceeds + pos.get("got", 0.0), pos["cost"] + pos.get("cost_closed", 0.0)
        risk = pos.get("risk0", pos["risk"])
        trades.append({"entry_time": str(s.index[pos["i"]]), "exit_time": str(s.index[i]),
                       "side": "long" if pos["side"] > 0 else "short",
                       "entry": pos["entry"], "exit": price, "reason": reason,
                       "pnl": got - cost, "pnl_pct": (got / cost - 1) * 100 if cost else 0.0,
                       "r": (got - cost) / risk if risk else 0.0})
        pos = None

    for i in range(start_i, len(s)):
        if pos is not None and (sell[i - 1] if pos["side"] > 0 else cover[i - 1]):
            close(i, o[i], "sinjal")
        elif pos is not None and gx is not None and gauge_exit_hit(cfg, pos, gx[i - 1]):
            close(i, o[i], f"shigjeta {cfg.gauge_exit_tf}")
        if days[i] != today:
            today, entries_today = days[i], 0
        if (pos is None and (buy[i - 1] or short[i - 1])
                and not (cfg.max_trades_per_day and entries_today >= cfg.max_trades_per_day)):
            side = 1 if buy[i - 1] else -1
            stop_pct = stop_distance_pct(cfg, o[i], atr[i - 1])
            sl, tp = exit_prices(cfg, o[i], stop_pct, side)
            ok = True
            if not np.isnan(sig_stop[i - 1]):     # stop dhe objektiv i vetë sinjalit
                sl, tp = sig_stop[i - 1], sig_target[i - 1]
                # Nëse hapja ka kërcyer përtej stop-it ose objektivit, sinjali nuk vlen më.
                ok = (sl < o[i] < tp) if side > 0 else (tp < o[i] < sl)
                stop_pct = abs(o[i] - sl) / o[i] * 100
            if ok:
                sized = size_position(cfg, cash, cash, o[i], stop_pct)
                if sized:
                    cost, qty, margin = sized
                    pos = {"i": i, "side": side, "entry": o[i], "qty": qty, "cost": cost, "margin": margin,
                           "best": o[i], "sl": sl, "tp": tp, "risk": qty * o[i] * stop_pct / 100,
                           "r0": abs(o[i] - sl)}
                    pos["risk0"] = pos["risk"]
                    cash -= cost
                    entries_today += 1
        if pos is not None:
            # Nëse i njëjti qiri prek edhe stop-in edhe fitimin, supozohet rasti më i keq (stop).
            long = pos["side"] > 0
            if (l[i] <= pos["sl"]) if long else (h[i] >= pos["sl"]):
                close(i, min(o[i], pos["sl"]) if long else max(o[i], pos["sl"]), "stop-loss")
            elif pos["tp"] and ((h[i] >= pos["tp"]) if long else (l[i] <= pos["tp"])):
                close(i, max(o[i], pos["tp"]) if long else min(o[i], pos["tp"]), "take-profit")
            elif cfg.tp_levels and (hits := tp_hits(cfg, pos, h[i], l[i], o[i])):
                for q, px, name in hits:
                    if q >= pos["qty"] * 0.9999:
                        close(i, px, "take-profit " + name)
                        break
                    cash += close_part(pos, q, px, fee)
                if pos is not None:
                    manage_stop(cfg, pos, h[i], l[i], atr[i])
            elif cfg.trailing_stop_pct or cfg.breakeven_r or cfg.lock_steps or cfg.trail_r or cfg.trail_atr or cfg.gauge_exit_r:
                manage_stop(cfg, pos, h[i], l[i], atr[i])     # njësoj si në portofol dhe në robotin live
        equity.append(cash + (value(c[i]) if pos else 0))
    if pos is not None:
        close(len(s) - 1, c[-1], "fund-testi")
        equity[-1] = cash

    eq = np.array(equity) if equity else np.array([start])
    wins = [t for t in trades if t["pnl"] > 0]
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = -sum(t["pnl"] for t in trades if t["pnl"] <= 0)
    peak = np.maximum.accumulate(eq)
    first = c[start_i] if len(s) > start_i else c[-1]
    return {
        "start": start, "end": float(eq[-1]),
        "return_pct": (eq[-1] / start - 1) * 100,
        "buy_hold_pct": (c[-1] / first - 1) * 100,
        "trades": len(trades), "wins": len(wins),
        "win_rate_pct": len(wins) / len(trades) * 100 if trades else 0.0,
        "profit_factor": gross_win / gross_loss if gross_loss else float("inf") if gross_win else 0.0,
        "max_drawdown_pct": float(((peak - eq) / peak).max() * 100),
        # R = fitimi i tregtisë pjesëtuar me rrezikun e saj (largësia deri te stop-i): mat strategjinë
        # pavarësisht madhësisë së pozicionit.
        "avg_r": float(np.mean([t["r"] for t in trades])) if trades else 0.0,
        "total_r": float(np.sum([t["r"] for t in trades])) if trades else 0.0,
        "trade_list": trades, "equity": eq.tolist(),
    }


def format_backtest(r: dict, cfg, symbol: str) -> str:
    return "\n".join([
        f"=== Backtest {symbol} ({cfg.timeframe}, strategjia {cfg.strategy}) | fitim "
        f"{'+%g%%' % cfg.take_profit_pct if cfg.take_profit_pct else 'i hapur'} / humbje "
        f"{'%g × ATR' % cfg.stop_loss_atr if cfg.stop_loss_atr else '−%g%%' % cfg.stop_loss_pct} ===",
        f"Kapitali: {r['start']:.2f} → {r['end']:.2f}  ({r['return_pct']:+.2f}%)",
        f"Mbajtja pa tregtuar (buy & hold) për krahasim: {r['buy_hold_pct']:+.2f}% e çmimit",
        f"Tregti: {r['trades']} | fituese: {r['wins']} ({r['win_rate_pct']:.1f}%) | "
        f"faktori i fitimit: {r['profit_factor']:.2f} | rënia maksimale: {r['max_drawdown_pct']:.2f}%",
        f"Në njësi rreziku (R): mesatarisht {r['avg_r']:+.2f}R për tregti, gjithsej {r['total_r']:+.1f}R",
    ])


def portfolio_backtest(frames: dict, cfg, market=None) -> dict:
    """Simulon robotin mbi shumë monedha me kapital të përbashkët, ashtu siç punon realisht.

    `frames`: {simboli: (qirinjtë, qirinjtë ditorë)}; `market`: (qirinjtë, ditorët) e tregut të filtrit
    (p.sh. BTC) ose None. Rregullat e robotit: deri në `max_open_positions` pozicione, madhësia sipas
    rrezikut, hyrje në hapjen e qiririt pas sinjalit, më të fortat të parat; blerje vetëm kur tregu është
    në ngritje dhe short vetëm kur është në rënie; këmbim i pozicionit më të dobët kur vendet janë plot.
    """
    import pandas as pd

    from .strategy import daily_trend

    syms = list(frames)
    idx = max((frames[k][0].index for k in syms), key=len)
    sig = {k: signal_frame(df, cfg, daily).reindex(idx) for k, (df, daily) in frames.items()}
    col = lambda name: np.column_stack([sig[k][name].to_numpy(float) for k in syms])
    flag = lambda name: np.column_stack([sig[k][name].fillna(False).to_numpy(bool) for k in syms])
    o, h, l, c, score, atr = (col(n) for n in ["open", "high", "low", "close", "score", "atr"])
    buy, sell, short, cover = (flag(n) for n in ["buy", "sell", "short", "cover"])
    gx = col("gauge_exit") if cfg.gauge_exit_r else None
    last = pd.DataFrame(c).ffill().to_numpy()      # çmimi i fundit i njohur (qirinj që mungojnë: fundjavë, pushime)
    lean = col("momentum") if cfg.strategy == "momentum" else score     # pozitiv = lart, negativ = poshtë
    up = down = np.ones(len(idx), bool)
    if market is not None and cfg.market_filter_symbol and cfg.daily_trend_ema:
        up = daily_trend(market[0], cfg, market[1]).reindex(idx).fillna(False).to_numpy(bool)
        down = daily_trend(market[0], cfg, market[1], down=True).reindex(idx).fillna(False).to_numpy(bool)
    fee, cash, pos, trades, equity, swaps = cfg.fee_pct / 100, float(cfg.paper_balance), {}, [], [], 0
    start = warmup(cfg) + 1

    def value(p, price):
        return position_value(p, price)

    def close(j, i, price, reason):
        nonlocal cash
        p = pos.pop(j)
        got = max(value(p, price) - p["qty"] * price * fee, 0.0)
        cash += got
        total, cost = got + p.get("got", 0.0), p["cost"] + p.get("cost_closed", 0.0)
        trades.append({"symbol": syms[j], "side": "long" if p["side"] > 0 else "short", "entry_time": str(idx[p["i"]]),
                       "exit_time": str(idx[i]), "entry": p["entry"], "exit": price, "reason": reason,
                       "pnl": total - cost, "pnl_pct": (total / cost - 1) * 100 if cost else 0.0})

    for i in range(start, len(idx)):
        for j in [j for j, p in pos.items() if (sell[i - 1, j] if p["side"] > 0 else cover[i - 1, j])
                  and not np.isnan(o[i, j])]:
            close(j, i, o[i, j], "sinjal")
        if gx is not None:          # shigjeta e daljes u kthye kundër pasi fitimi arriti +R
            for j in [j for j, p in pos.items() if not np.isnan(o[i, j]) and gauge_exit_hit(cfg, p, gx[i - 1, j])]:
                close(j, i, o[i, j], f"shigjeta {cfg.gauge_exit_tf}")
        wanted = []
        for j in range(len(syms)):
            if j in pos or np.isnan(o[i, j]):
                continue
            if buy[i - 1, j] and up[i - 1]:
                wanted.append((np.nan_to_num(lean[i - 1, j], nan=-999.0), j, 1))
            elif short[i - 1, j] and down[i - 1]:
                wanted.append((np.nan_to_num(-lean[i - 1, j], nan=-999.0), j, -1))
        wanted.sort(reverse=True)
        total = cash + sum(value(p, last[i - 1, j] if np.isfinite(last[i - 1, j]) else p["entry"]) for j, p in pos.items())
        for strength, j, side in wanted:
            if len(pos) >= cfg.max_open_positions:
                if not (cfg.rotate and cfg.strategy == "momentum"):
                    break
                weak = min(pos, key=lambda k: pos[k]["side"] * lean[i - 1, k])
                if strength > pos[weak]["side"] * lean[i - 1, weak] + cfg.rotate_margin_pct and not np.isnan(o[i, weak]):
                    close(weak, i, o[i, weak], f"këmbim me {syms[j]}")
                    swaps += 1
                else:
                    break
            if not np.isfinite(o[i, j]) or o[i, j] <= 0:
                continue                 # qiri që mungon (p.sh. treg i mbyllur): s'ka hyrje
            stop_pct = stop_distance_pct(cfg, o[i, j], atr[i - 1, j])
            sized = size_position(cfg, total, cash, o[i, j], stop_pct, sum(position_risk(p) for p in pos.values()))
            if not sized:
                if cash <= 0:
                    break
                continue                 # rreziku i përbashkët është plot; kandidati tjetër s'mund të hyjë as ai
            cost, qty, margin = sized
            sl, tp = exit_prices(cfg, o[i, j], stop_pct, side)
            pos[j] = {"i": i, "side": side, "entry": o[i, j], "qty": qty, "cost": cost, "margin": margin,
                      "sl": sl, "tp": tp, "best": o[i, j], "r0": abs(o[i, j] - sl)}
            cash -= cost
        for j in list(pos):     # stop-i kontrollohet i pari: rasti më i keq kur preken të dy brenda një qiriri
            p, long = pos[j], pos[j]["side"] > 0
            if (l[i, j] <= p["sl"]) if long else (h[i, j] >= p["sl"]):
                close(j, i, min(o[i, j], p["sl"]) if long else max(o[i, j], p["sl"]), "stop-loss")
            elif p["tp"] and ((h[i, j] >= p["tp"]) if long else (l[i, j] <= p["tp"])):
                close(j, i, max(o[i, j], p["tp"]) if long else min(o[i, j], p["tp"]), "take-profit")
            elif cfg.tp_levels and (hits := tp_hits(cfg, p, h[i, j], l[i, j], o[i, j])):
                for q, px, name in hits:
                    if q >= p["qty"] * 0.9999:
                        close(j, i, px, "take-profit " + name)
                        break
                    cash += close_part(p, q, px, fee)
                if j in pos:
                    manage_stop(cfg, p, h[i, j], l[i, j], atr[i, j])
            elif cfg.trailing_stop_pct or cfg.breakeven_r or cfg.lock_steps or cfg.trail_r or cfg.trail_atr or cfg.gauge_exit_r:
                manage_stop(cfg, p, h[i, j], l[i, j], atr[i, j])     # stop-i ndjek çmimin (pas qiririt, pa parë të ardhmen)
        equity.append(cash + sum(value(p, last[i, j] if np.isfinite(last[i, j]) else p["entry"]) for j, p in pos.items()))

    eq = pd.Series(equity, index=idx[start:])
    monthly = eq.resample("ME").last().pct_change().dropna() * 100
    peak = eq.cummax()
    half = len(eq) // 2
    hold = [frames[k][0]["close"].iloc[-1] / frames[k][0]["close"].iloc[min(start, len(frames[k][0]) - 1)] - 1 for k in syms]
    return {
        "symbols": len(syms), "from": str(idx[start].date()), "to": str(idx[-1].date()),
        "start": float(cfg.paper_balance), "end": float(eq.iloc[-1]),
        "return_pct": (eq.iloc[-1] / cfg.paper_balance - 1) * 100,
        "first_half_pct": (eq.iloc[half] / cfg.paper_balance - 1) * 100,
        "second_half_pct": (eq.iloc[-1] / eq.iloc[half] - 1) * 100,
        "max_drawdown_pct": float(((peak - eq) / peak).max() * 100),
        "buy_hold_pct": float(np.mean(hold) * 100),
        "trades": len(trades), "win_rate_pct": sum(t["pnl"] > 0 for t in trades) / len(trades) * 100 if trades else 0.0,
        "long_pnl": sum(t["pnl"] for t in trades if t["side"] == "long"),
        "short_pnl": sum(t["pnl"] for t in trades if t["side"] == "short"), "swaps": swaps,
        "months_up": int((monthly > 0.05).sum()), "months_flat": int((monthly.abs() <= 0.05).sum()),
        "months_down": int((monthly < -0.05).sum()),
        "worst_month_pct": float(monthly.min()) if len(monthly) else 0.0,
        "best_month_pct": float(monthly.max()) if len(monthly) else 0.0,
        "monthly": monthly, "equity": eq, "trade_list": trades,
    }


def format_portfolio(r: dict, cfg) -> str:
    return "\n".join([
        f"=== Portofoli: {r['symbols']} monedha, {r['from']} – {r['to']} | deri në {cfg.max_open_positions} pozicione, "
        f"rrezik {cfg.risk_per_trade_pct:g}% për tregti ===",
        f"Kapitali: {r['start']:.2f} → {r['end']:.2f}  ({r['return_pct']:+.2f}%) | rënia maksimale: {r['max_drawdown_pct']:.1f}%",
        f"Gjysma e parë: {r['first_half_pct']:+.1f}% | gjysma e dytë: {r['second_half_pct']:+.1f}%",
        f"Muajt: {r['months_up']} me fitim, {r['months_flat']} rreth zeros, {r['months_down']} me humbje | "
        f"më i miri {r['best_month_pct']:+.1f}%, më i keqi {r['worst_month_pct']:+.1f}%",
        f"Tregti: {r['trades']} | fituese: {r['win_rate_pct']:.0f}% | nga blerjet {r['long_pnl']:+.0f}, nga short-et "
        f"{r['short_pnl']:+.0f} {cfg.quote} | këmbime: {r['swaps']}",
        f"Mbajtja pa tregtuar e të gjitha monedhave (mesatarja): {r['buy_hold_pct']:+.1f}%",
        "Kujdes: monedhat janë zgjedhur sipas volumit të sotëm, pra janë ato që mbijetuan; rezultati real ka gjasa të dalë më i dobët.",
    ])
