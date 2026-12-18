import streamlit as st
import time
from quant_engine import QuantEngine

st.set_page_config(page_title="MEXC Quant Terminal", layout="wide")
st.title("⚡ MEXC BTCUSDT Quant Bot (Web & Mobile)")

st.sidebar.header("⚙️ Parametrat e Riskut")
timeframe = st.sidebar.selectbox("Timeframe i Qiririt", ["15m", "1h"], index=0)
leverage = st.sidebar.slider("Leva (Isolated)", min_value=5, max_value=50, value=15, step=5)
st.sidebar.caption("Rreziku: 0.75% e kapitalit | Marzhë maksimale: 20% e kapitalit")
auto_refresh = st.sidebar.checkbox("🔄 Auto-Refresh (Çdo 10 sekonda)", value=True)

engine = QuantEngine(timeframe=timeframe)
data = engine.get_live_analysis(leverage=leverage)

if data["status"] == "ERROR":
    st.error(f"Gabim lidhjeje me bursën: {data['message']}")
else:
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Çmimi Live (BTCUSDT)", f"{data['price']:,.1f} $", f"RSI: {data['rsi']}")
    col2.metric("Sinjali Aktual", data["signal"], f"Besueshmëria: {data['confidence']}")
    col3.metric("Probabiliteti Drejtues", f"{data['bear_prob']}% Bearish", f"{data['bull_prob']}% Bullish")
    col4.metric("Marzha e Rekomanduar", f"{data['margin_rec']} USDT", f"Leva: {leverage}x")

    st.info(f"**Analiza e Qiririt ({data['time']}):** {data['reason']} | Bishti Lart: `{data['upper_wick']}$` | Bishti Poshtë: `{data['lower_wick']}$`")

    st.subheader(f"🎯 Niveli i Urdhrave (Llogaritur për skenar {data['calc_side']})")
    c1, c2, c3, c4 = st.columns(4)
    c1.success(f"**Hyrja (Entry):**\n\n`{data['price']:,.1f}`")
    c2.success("**Dalja:**\n\nkur trendi kthehet (BE pas 2R, shkallë 4R→2R…)" if not data['tp_price']
               else f"**Take Profit:**\n\n`{data['tp_price']:,.1f}`")
    c3.warning(f"**Stop Loss (SL, -1.2 ATR 1h):**\n\n`{data['sl_price']:,.1f}`")
    c4.error(f"**Çmimi i Likuidimit:**\n\n`{data['liq_price']:,.1f}` (Me {leverage}x)")

    st.subheader("📊 Pozicioni i Moving Averages (Fiks si në MEXC)")
    m1, m2, m3, m4 = st.columns(4)
    m1.write(f"**MA5:** `{data['ma5']}`")
    m2.write(f"**MA10:** `{data['ma10']}`")
    m3.write(f"**MA30:** `{data['ma30']}`")
    m4.write(f"**MA60:** `{data['ma60']}`")

    chart_df = data["df"][['close', 'MA5', 'MA30', 'MA60', 'BB_UPPER', 'BB_LOWER']]
    st.line_chart(chart_df)

if auto_refresh:
    time.sleep(10)
    st.rerun()
