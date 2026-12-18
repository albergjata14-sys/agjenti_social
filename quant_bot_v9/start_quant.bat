@echo off
rem Nis Quant Bot pa VS Code. Kjo dritare duhet te mbetet e hapur: mbyllja e saj ndal robotin.
rem --auto: roboti dhe analisti nisen vete pas 3 sekondash (pa shtypur butonin).
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
if exist venv\Scripts\python.exe set PY=venv\Scripts\python.exe
%PY% app_desktop.py --auto
echo Roboti Quant u ndal.
pause
