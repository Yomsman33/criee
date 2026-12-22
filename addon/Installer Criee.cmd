@echo off
chcp 65001 >nul
title Installation de Criee
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0outils\criee.ps1" -Installer
echo.
pause
