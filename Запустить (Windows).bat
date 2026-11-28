@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
title ИИ-агент
cd /d "%~dp0"

set "PYTHON_CMD="
where python >nul 2>&1 && set "PYTHON_CMD=python"
if not defined PYTHON_CMD where py >nul 2>&1 && set "PYTHON_CMD=py"
if defined PYTHON_CMD goto :have_python

echo [1/4] Python не найден, устанавливаю (один раз)...
winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements --silent
echo.
echo Python установлен. Запусти этот файл ещё раз двойным кликом.
pause
exit /b

:have_python
set "OLLAMA_EXE=ollama"
where ollama >nul 2>&1 && goto :have_ollama
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
    set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
    goto :have_ollama
)
echo [2/4] Ollama не найдена, скачиваю и устанавливаю (один раз, ~1 ГБ)...
curl -L -o OllamaSetup.exe https://ollama.com/download/OllamaSetup.exe
if not exist OllamaSetup.exe (
    echo Не удалось скачать Ollama. Скачай вручную: https://ollama.com/download
    pause
    exit /b
)
OllamaSetup.exe /VERYSILENT /NORESTART
set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
del OllamaSetup.exe >nul 2>&1

:have_ollama
echo [3/4] Проверяю модели (при первом запуске скачаются сами, ~6 ГБ)...
curl -s -o nul http://localhost:11434 || start "" /min "!OLLAMA_EXE!" serve
timeout /t 3 /nobreak >nul
!OLLAMA_EXE! list | findstr /c:"qwen2.5:7b" >nul || !OLLAMA_EXE! pull qwen2.5:7b
!OLLAMA_EXE! list | findstr /c:"llava:7b" >nul || !OLLAMA_EXE! pull llava:7b

echo [4/4] Запускаю агента...
!PYTHON_CMD! -m pip install -r requirements.txt --quiet --disable-pip-version-check
!PYTHON_CMD! agent.py
echo.
echo Агент завершён.
pause
