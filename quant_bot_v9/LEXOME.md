# Quant Bot v9 (përmirësimet e robotit MEXC Quant v8)

## Çfarë ndryshoi dhe pse
Testi historik i v8 (BTC 15m, 1 vit) dha −53% deri −73% (profit factor 0.7–0.8), njësoj si rezultati live
(30 tregti, 15/15, −3.8%): fitoret priteshin te ~0.5–1R nga breakeven-i i hershëm dhe trailing-u, ndërsa
humbjet mbeteshin 1R të plota.

| Ndryshimi | v8 | v9 |
|---|---|---|
| Breakeven | pas 1.5 ATR (~1.25R) | pas **2R** |
| Trailing | nga 2 ATR, 1.6 ATR larg | **i fikur**; në vend të tij shkalla 4R→+2R, 6R→+4R, 8R→+6R |
| Take profit | 4 ATR | **pa TP fiks**: dalje kur 3 nga 4 intervale kthehen kundër |
| Sinjali | qiriri i hapur (çdo 10 s) | **vetëm qiriri i mbyllur**, një hyrje për qiri |
| Kostoja e llogaritur | 0.10% vajtje-ardhje | 0.04% (MEXC futures taker ~0.02% për anë) |
| Rreziku | 1.5% | **0.75%** |
| "Analisti AI" (RSI2) | ndryshonte pragjet | **i fikur** (RSI2 20/80 doli më keq) |

Testi me rregullat v9 (kosto 0.04%, rrezik 1.5% për krahasim): +62% / rënia max 28%.
Me 0.75% rrezik rënia përgjysmohet. Kujdes: me kosto 0.10% del vetëm +10%, dhe në 1h nuk funksionon;
avantazhi është i hollë, prandaj mbetet në DEMO.

## Si instalohet (në dosjen e robotit Quant)
1. Bëj kopje rezervë të dosjes (sidomos `bot_memory.db` dhe `telegram_config.json`).
2. Kopjo këtu: `risk_engine_v8.py`, `quant_engine.py`, `app_desktop.py`, `app_streamlit.py`,
   `test_risk_engine_v8.py`, `test_quant_engine_v9.py`, `test_app_payload_v9.py`, `start_quant.bat`.
   MOS zëvendëso `bot_memory.db`, `telegram_config.json` dhe `telegram_notifier.py`.
3. `python -m pytest -q` → 10 passed.
4. Nis me dy-klik te `start_quant.bat` (pa VS Code). Pozicioni i hapur ruhet dhe rikthehet nga memoria.

## Pa VS Code
`start_quant.bat` hap robotin në dritaren e vet. Kur mbyll VS Code, roboti vazhdon. Për ta nisur vetë kur
ndizet kompjuteri: Win+R → `shell:startup` → vendos aty një shkurtore (shortcut) të `start_quant.bat`.
