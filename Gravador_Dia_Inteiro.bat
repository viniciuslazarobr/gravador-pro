@echo off
chcp 65001 >nul
title GravadorPro - Modo Dia Inteiro (Disco Direto)
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel%==0 (
    start /b "" cmd /c "timeout /t 1 /nobreak >nul & start http://127.0.0.1:8765/GravadorPro.html"
    python servidor_gravacao.py
    goto :eof
)

echo Python nao encontrado. Abrindo em modo portatil no navegador...
start "" "%~dp0GravadorPro.html"
