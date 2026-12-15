@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
chcp 65001 >nul
title Аврора — ИИ-агент

if not exist "desktop\app.py" (
    echo ОШИБКА: рядом с лаунчером нет папки desktop с файлом app.py
    echo Скачай ВСЕ файлы в одну папку и запусти из распакованной папки.
    pause
    exit /b
)

if not exist agent.py (
    echo ОШИБКА: рядом с лаунчером нет файла agent.py
    echo Скачай ВСЕ файлы репозитория в одну папку ^(кнопка Code ^> Download ZIP^),
    echo распакуй архив и запускай .bat из распакованной папки, а не из архива.
    pause
    exit /b
)

set "PYTHON_CMD="

py --version >nul 2>&1 && set "PYTHON_CMD=py"
if not defined PYTHON_CMD python --version >nul 2>&1 && set "PYTHON_CMD=python"
if not defined PYTHON_CMD if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYTHON_CMD if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PYTHON_CMD if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"

if defined PYTHON_CMD goto have_python

echo [1/4] Python не найден. Устанавливаю...
where winget >nul 2>&1 || goto no_winget
winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements --silent
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYTHON_CMD (
    echo Python установлен. Запусти этот файл ещё раз.
    pause
    exit /b
)
goto have_python

:no_winget
echo На этом Windows нет winget. Открываю страницу загрузки Python...
start https://www.python.org/downloads/
echo Установи Python, обязательно отметив галочку "Add python.exe to PATH",
echo затем запусти этот файл ещё раз.
pause
exit /b

:have_python
set "OLLAMA_EXE=ollama"
where ollama >nul 2>&1 && goto have_ollama
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
    set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
    goto have_ollama
)
echo [2/4] Ollama не найдена. Скачиваю и устанавливаю (один раз)...
where curl >nul 2>&1 && curl -L -o OllamaSetup.exe https://ollama.com/download/OllamaSetup.exe
if not exist OllamaSetup.exe powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://ollama.com/download/OllamaSetup.exe' -OutFile 'OllamaSetup.exe'"
if not exist OllamaSetup.exe (
    echo Не удалось скачать Ollama. Скачай вручную: https://ollama.com/download
    echo и установи, затем запусти этот файл ещё раз.
    pause
    exit /b
)
OllamaSetup.exe /VERYSILENT /NORESTART
set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
del OllamaSetup.exe >nul 2>&1

:have_ollama
echo [3/4] Проверяю модели (при первом запуске скачаются сами, ~6 ГБ — это долго)...
curl -s -o nul http://localhost:11434 2>nul || start "" /min "!OLLAMA_EXE!" serve
timeout /t 3 /nobreak >nul
"!OLLAMA_EXE!" list 2>nul | findstr /c:"qwen2.5:7b" >nul || "!OLLAMA_EXE!" pull qwen2.5:7b
"!OLLAMA_EXE!" list 2>nul | findstr /c:"qwen2.5vl:3b" >nul || "!OLLAMA_EXE!" pull qwen2.5vl:3b

echo [4/4] Запускаю агента...
"!PYTHON_CMD!" -m pip install -r requirements.txt --quiet --disable-pip-version-check
"!PYTHON_CMD!" -m pip install pywebview --quiet --disable-pip-version-check
"!PYTHON_CMD!" "desktop\app.py"

echo.
echo Аврора закрыта. Окно можно закрыть.
pause
