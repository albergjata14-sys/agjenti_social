@echo off
rem Roboti ne llogarine DEMO te MetaTrader 5 (BTCUSD). MT5 duhet te jete i hapur, i kycur dhe me Algo Trading te ndezur.
rem Ekipi (start_ekipi.bat) vazhdon me vete; ky robot ruan gjendjen ne crypto_bot_state_mt5_live.json.
cd /d "%~dp0"
set PYTHONUTF8=1
.venv\Scripts\python -c "import MetaTrader5" 2>nul || .venv\Scripts\python -m pip install MetaTrader5
.venv\Scripts\python -m crypto_bot nis --live --exchange mt5 --short
echo Roboti i MT5 u ndal.
pause
