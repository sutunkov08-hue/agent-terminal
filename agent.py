import json
import os
import sys

import requests

from tools import (
    ask_vision,
    list_dir,
    mouse_click,
    mouse_move,
    open_app,
    press_keys,
    read_file,
    run_command,
    screen_size,
    scroll,
    take_screenshot,
    type_text,
)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
CHAT_MODEL = os.environ.get("AGENT_MODEL", "qwen2.5:7b")
VISION_MODEL = os.environ.get("AGENT_VISION_MODEL", "llava:7b")
CONFIRM_COMMANDS = "--yes" not in sys.argv

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open a program, file, folder or URL on the user's computer (browser, calculator, website, etc.)",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "URL like https://youtube.com, app name like chrome / firefox / notepad, or file path",
                    }
                },
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Run a shell/terminal command on the user's computer and return its output",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "The command to run"},
                    "timeout": {"type": "integer", "description": "Timeout in seconds, default 30"},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": "Type text into the currently focused window as if the user typed it on the keyboard",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "press_keys",
            "description": "Press a key or key combination, e.g. 'enter', 'ctrl+c', 'alt+tab', 'win'",
            "parameters": {
                "type": "object",
                "properties": {"keys": {"type": "string", "description": "Keys joined by '+', e.g. ctrl+s"}},
                "required": ["keys"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mouse_move",
            "description": "Move the mouse cursor to pixel coordinates (x, y)",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                },
                "required": ["x", "y"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mouse_click",
            "description": "Click the mouse, optionally at coordinates. Buttons: left, right, middle. Use clicks=2 for double click",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "button": {"type": "string", "enum": ["left", "right", "middle"]},
                    "clicks": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "scroll",
            "description": "Scroll the mouse wheel. Positive is up, negative is down",
            "parameters": {
                "type": "object",
                "properties": {"amount": {"type": "integer"}},
                "required": ["amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "look_at_screen",
            "description": "Take a screenshot of the current screen and describe/analyze what is visible. Use this whenever the user asks what is on the screen or before clicking something",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "What to look for or describe on the screen",
                    }
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "screen_size",
            "description": "Get screen resolution in pixels",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List files and folders in a directory on the computer",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Directory path, default is current"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the contents of a text file",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
]

SYSTEM_PROMPT = (
    "You are a computer-control assistant running in the user's terminal. "
    "You control the user's real computer: you can open apps and websites, run commands, "
    "type, press keys, move the mouse, click, scroll, take screenshots and see the screen, "
    "and read files. The user speaks Russian - always answer in Russian unless asked otherwise. "
    "Before clicking or typing into the GUI, look_at_screen first to find the right coordinates. "
    "Do one small step at a time and check the result before continuing. "
    "Never do destructive things (deleting files, formatting, shutting down) unless the user "
    "explicitly asked for exactly that."
)

DANGEROUS = ("rm -rf /", "mkfs", "format ", "shutdown", "del /f /s /q c:\\")


def confirm(text: str) -> bool:
    print(f"\n\033[33m[ТРЕБУЕТСЯ ПОДТВЕРЖДЕНИЕ]\033[0m {text}")
    try:
        answer = input("Выполнить? [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("y", "yes", "д", "да")


def execute(name: str, args: dict) -> str:
    if name == "open_app":
        return open_app(args["target"])
    if name == "run_command":
        cmd = args["command"]
        if any(d in cmd.lower() for d in DANGEROUS):
            return "BLOCKED: this command is too dangerous and will not be executed."
        if CONFIRM_COMMANDS and not confirm(cmd):
            return "User declined this command. Ask what to do instead."
        return run_command(cmd, int(args.get("timeout", 30)))
    if name == "type_text":
        return type_text(args["text"])
    if name == "press_keys":
        return press_keys(args["keys"])
    if name == "mouse_move":
        return mouse_move(args["x"], args["y"])
    if name == "mouse_click":
        return mouse_click(args.get("x"), args.get("y"), args.get("button", "left"), args.get("clicks", 1))
    if name == "scroll":
        return scroll(args["amount"])
    if name == "screen_size":
        return screen_size()
    if name == "list_dir":
        return list_dir(args.get("path", "."))
    if name == "read_file":
        return read_file(args["path"])
    if name == "look_at_screen":
        path = take_screenshot()
        return ask_vision(path, args["question"], VISION_MODEL, OLLAMA_URL)
    return f"Unknown tool: {name}"


def chat(messages: list) -> dict:
    resp = requests.post(
        f"{OLLAMA_URL}/api/chat",
        json={
            "model": CHAT_MODEL,
            "messages": messages,
            "tools": TOOLS,
            "stream": False,
            "options": {"num_ctx": 8192},
        },
        timeout=600,
    )
    resp.raise_for_status()
    return resp.json()["message"]


def main() -> None:
    print("=" * 60)
    print("  Терминальный ИИ-агент  (локальный, бесплатный, через Ollama)")
    print(f"  Модель: {CHAT_MODEL} | Зрение: {VISION_MODEL}")
    print("  Команды: exit / выход — выйти, reset — очистить диалог")
    print("  Чтобы агент двигал мышь: быстро отведи мышь в угол экрана (аварийная остановка)")
    print("=" * 60)

    if not check_ollama():
        return

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    while True:
        try:
            user_input = input("\n\033[36mТы >\033[0m ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nПока!")
            break
        if not user_input:
            continue
        if user_input.lower() in ("exit", "quit", "выход"):
            print("Пока!")
            break
        if user_input.lower() == "reset":
            messages = [{"role": "system", "content": SYSTEM_PROMPT}]
            print("Диалог очищен.")
            continue

        messages.append({"role": "user", "content": user_input})

        for _ in range(15):
            try:
                message = chat(messages)
            except requests.ConnectionError:
                print("\033[31mОшибка: Ollama не запущена. Запусти: ollama serve\033[0m")
                break
            except requests.HTTPError as e:
                print(f"\033[31mОшибка модели: {e}. Проверь: ollama pull {CHAT_MODEL}\033[0m")
                break

            messages.append(message)

            tool_calls = message.get("tool_calls")
            if not tool_calls:
                content = message.get("content", "").strip()
                if content:
                    print(f"\n\033[32mАгент >\033[0m {content}")
                break

            for call in tool_calls:
                fn = call["function"]
                name = fn["name"]
                args = fn.get("arguments") or {}
                print(f"\033[35m→ {name}({', '.join(f'{k}={v}' for k, v in list(args.items())[:2])})\033[0m")
                try:
                    result = execute(name, args)
                except Exception as e:
                    result = f"Tool error: {e}"
                messages.append({"role": "tool", "content": str(result), "name": name})
        else:
            print("\033[33mДостигнут лимит шагов на одно сообщение.\033[0m")


def check_ollama() -> bool:
    try:
        requests.get(f"{OLLAMA_URL}/api/tags", timeout=5)
        return True
    except requests.ConnectionError:
        print("\033[31mOllama не найдена или не запущена.")
        print("1. Установи с https://ollama.com/download")
        print(f"2. Скачай модель: ollama pull {CHAT_MODEL}")
        print(f"3. Скачай модель зрения: ollama pull {VISION_MODEL}")
        print("4. Запусти: ollama serve\033[0m")
        return False


if __name__ == "__main__":
    main()
