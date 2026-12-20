@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto python
py -3 -m radar.local_ui
goto end
:python
python -m radar.local_ui
:end
if errorlevel 1 pause
