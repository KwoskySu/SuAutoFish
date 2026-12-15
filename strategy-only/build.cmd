@echo off
powershell.exe -NoProfile -File "%~dp0..\Build.ps1" -StrategyOnly %*
exit /b %ERRORLEVEL%
