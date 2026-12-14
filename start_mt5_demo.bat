@echo off
rem Roboti ne llogarine DEMO te MetaTrader 5 (BTCUSD). MT5 duhet te jete i hapur, i kycur dhe me Algo Trading te ndezur.
rem Strategjia f_mtf30_kufi: 1D/8h/4h ne nje drejtim, hyrje me terheqje ne 30m, dalje kur kthehet trendi 4h, stop 2.5xATR,
rem pa hyrje kur cmimi eshte me shume se 6 ATR larg vijes se trendit 4h (3 vjet: +88% kundrejt +76% pa filter).
rem Per t'u kthyer te f_mtf30 pa filter: ndrysho --kandidat f_mtf30_kufi ne --kandidat f_mtf30.
rem (Me spread-in e MT5 ~0.04% del me mire se A ne 3 vjet: +77% kundrejt +35%.)
rem Ekipi (start_ekipi.bat) vazhdon me vete; ky robot ruan gjendjen ne crypto_bot_state_mt5_live.json.
cd /d "%~dp0"
set PYTHONUTF8=1
.venv\Scripts\python -c "import MetaTrader5" 2>nul || .venv\Scripts\python -m pip install MetaTrader5
.venv\Scripts\python -m crypto_bot nis --live --exchange mt5 --short --kandidat f_mtf30_kufi
echo Roboti i MT5 u ndal.
pause
