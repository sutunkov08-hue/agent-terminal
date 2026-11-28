#!/usr/bin/env bash
set -e
echo "=== Установка терминального ИИ-агента ==="

if ! command -v ollama >/dev/null 2>&1; then
  echo "Устанавливаю Ollama..."
  curl -fsSL https://ollama.com/install.sh | sh
fi

echo "Скачиваю модели (это займёт время)..."
ollama pull qwen2.5:7b
ollama pull llava:7b

pip install -r requirements.txt

if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get install -y scrot xdotool 2>/dev/null || true
fi

echo "Готово! Запуск: python3 agent.py"
