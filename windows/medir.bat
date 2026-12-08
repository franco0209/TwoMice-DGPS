@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0medir.ps1" %*
pause
