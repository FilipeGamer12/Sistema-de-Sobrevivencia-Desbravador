@echo off
rem Roda os testes automaticos do S.S.D.
rem As telas sao testadas no Chrome ou no Edge que ja estao no computador (sem baixar outro navegador).
cd /d "%~dp0"
.venv\Scripts\python -m pip install -q pytest httpx2 playwright
.venv\Scripts\python -m pytest -q tests
pause
