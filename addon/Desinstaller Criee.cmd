@echo off
chcp 65001 >nul
title Desinstallation de Criee
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0outils\criee.ps1" -Desinstaller
echo.
pause
