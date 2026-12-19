@echo off
rem Roboti ne llogarine DEMO te MetaTrader 5 (BTCUSD dhe XAUUSD, nje pozicion secili, rrezik 0.5% secili). MT5 duhet te jete i hapur, i kycur dhe me Algo Trading te ndezur.
rem Strategjia f_mtf30_kufi_shkalle: 1D/8h/4h ne nje drejtim, hyrje me terheqje ne 30m, dalje kur kthehet trendi 4h, stop 2.5xATR,
rem pa hyrje kur cmimi eshte me shume se 6 ATR larg vijes se trendit 4h, stop ne entry te 2R,
rem dhe kycja me shkalle: te 4R stopi shkon +2R, te 6R +4R, te 8R +6R (3 vjet: +97%/renia 11% kundrejt +90%/16%).
rem Per t'u kthyer pa shkalle: ndrysho --kandidat f_mtf30_kufi_shkalle ne --kandidat f_mtf30_kufi.
rem Ari (XAUUSD) u shtua 19 dhjetor: 5 vjet me kostot reale te IC +143%, renia 13%. Per vetem BTC: hiq ,XAUUSD.
rem Ekipi (start_ekipi.bat) vazhdon me vete; ky robot ruan gjendjen ne crypto_bot_state_mt5_live.json.
cd /d "%~dp0"
set PYTHONUTF8=1
.venv\Scripts\python -c "import MetaTrader5" 2>nul || .venv\Scripts\python -m pip install MetaTrader5
.venv\Scripts\python -m crypto_bot nis --live --exchange mt5 --short --kandidat f_mtf30_kufi_shkalle --symbol BTCUSD,XAUUSD
echo Roboti i MT5 u ndal.
pause
