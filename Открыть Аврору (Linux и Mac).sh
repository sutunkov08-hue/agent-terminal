#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1

if ! command -v curl >/dev/null 2>&1; then
  echo "Нужен curl для установки. Установи его и запусти снова."
  exit 1
fi

if ! command -v ollama >/dev/null 2>&1; then
  echo "[1/4] Устанавливаю Ollama (один раз)..."
  curl -fsSL https://ollama.com/install.sh | sh
fi

if ! curl -s http://localhost:11434 >/dev/null 2>&1; then
  echo "Запускаю Ollama в фоне..."
  (ollama serve >/dev/null 2>&1 &)
  sleep 3
fi

echo "[2/4] Проверяю модели (при первом запуске скачаются сами)..."
ollama list | grep -q "qwen2.5:7b" || ollama pull qwen2.5:7b
ollama list | grep -q "qwen2.5vl:3b" || ollama pull qwen2.5vl:3b

echo "[3/4] Проверяю зависимости..."
RUN_PY="python3"
if ! python3 -c "import pyautogui, pyperclip, requests, webview" >/dev/null 2>&1; then
  python3 -m pip install -q -r requirements.txt 2>/dev/null || true
fi
if ! python3 -c "import pyautogui, pyperclip, requests, webview" >/dev/null 2>&1; then
  echo "Создаю виртуальное окружение .venv..."
  python3 -m venv .venv
  . .venv/bin/activate
  pip install -q -r requirements.txt
  RUN_PY="python"
fi

echo "[4/4] Запускаю агента..."
"$RUN_PY" desktop/app.py
