@echo off
cd /d "%~dp0\.."
set PYTHONPATH=src
C:\Users\ustcr\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m market_belief_backtester.gui_app
