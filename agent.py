import json
import os
import re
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
FALLBACK_MODEL = "qwen2.5:3b"
CONFIRM_COMMANDS = "--yes" not in sys.argv

NUM_GPU = None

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

GPU_ERROR_WORDS = (
    "vulkan",
    "cuda",
    "rocm",
    "metal",
    "gpu",
    "vram",
    "allocate",
    "allocation",
    "buffer",
)


class ModelError(Exception):
    def __init__(self, status, detail):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


def enable_windows_colors():
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass


def ollama_version() -> tuple:
    try:
        v = requests.get(f"{OLLAMA_URL}/api/version", timeout=10).json().get("version", "")
        nums = re.findall(r"\d+", v)
        return tuple(int(n) for n in nums[:3]) if nums else (0,)
    except Exception:
        return (0,)


def model_exists(model: str) -> bool:
    tags = requests.get(f"{OLLAMA_URL}/api/tags", timeout=15).json()
    names = [m.get("name", "") for m in tags.get("models", [])]
    if model in names:
        return True
    base = model.split(":")[0]
    return ":" not in model and base in [n.split(":")[0] for n in names]


def pull_model(model: str) -> None:
    print(f"\nСкачиваю модель {model} (это нужно один раз)...")
    resp = requests.post(
        f"{OLLAMA_URL}/api/pull",
        json={"model": model, "stream": True},
        stream=True,
        timeout=3600,
    )
    if resp.status_code != 200:
        raise ModelError(resp.status_code, resp.text[:300])
    for line in resp.iter_lines():
        if not line:
            continue
        data = json.loads(line)
        if "error" in data:
            raise ModelError(500, data["error"])
        total = data.get("total")
        done = data.get("completed")
        if total and done:
            pct = int(done * 100 / total)
            mb = done // (1024 * 1024)
            total_mb = total // (1024 * 1024)
            print(f"\r  {pct}%  ({mb} из {total_mb} МБ)   ", end="", flush=True)
    print(f"\nМодель {model} готова.")


def ensure_model(model: str) -> None:
    if not model_exists(model):
        pull_model(model)


def chat(messages: list, model: str = None, with_tools: bool = True) -> dict:
    options = {"num_ctx": 4096}
    if NUM_GPU is not None:
        options["num_gpu"] = NUM_GPU
    payload = {
        "model": model or CHAT_MODEL,
        "messages": messages,
        "stream": False,
        "options": options,
    }
    if with_tools:
        payload["tools"] = TOOLS
    resp = requests.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=600)
    if resp.status_code != 200:
        try:
            detail = resp.json().get("error", "")
        except Exception:
            detail = ""
        raise ModelError(resp.status_code, detail or resp.text[:300])
    return resp.json()["message"]


def probe(model: str):
    try:
        chat([{"role": "user", "content": "Say OK"}], model=model, with_tools=True)
        return True, ""
    except ModelError as e:
        return False, e.detail


def looks_like_gpu_error(detail: str) -> bool:
    low = detail.lower()
    return any(w in low for w in GPU_ERROR_WORDS)


def repair_chat_model(last_detail: str = "") -> bool:
    global NUM_GPU, CHAT_MODEL

    if NUM_GPU != 0 and last_detail and looks_like_gpu_error(last_detail):
        print("\033[33mПроблема с видеокартой. Переключаюсь на процессор (работает медленнее, но надёжно)...\033[0m")
        NUM_GPU = 0
        ok, detail = probe(CHAT_MODEL)
        if ok:
            print("\033[32mГотово! Модель работает на процессоре.\033[0m")
            return True
        last_detail = detail

    print("\033[33mПерекачиваю модель заново...\033[0m")
    try:
        pull_model(CHAT_MODEL)
    except ModelError as e:
        print(f"\033[31mНе удалось скачать: {e.detail}\033[0m")

    ok, detail = probe(CHAT_MODEL)
    if ok:
        return True
    if NUM_GPU != 0 and looks_like_gpu_error(detail):
        NUM_GPU = 0
        print("\033[33mПереключаюсь на процессор...\033[0m")
        ok, detail = probe(CHAT_MODEL)
        if ok:
            print("\033[32mГотово! Модель работает на процессоре.\033[0m")
            return True

    print(f"\033[33mПробую модель поменьше: {FALLBACK_MODEL}\033[0m")
    try:
        ensure_model(FALLBACK_MODEL)
    except ModelError as e:
        print(f"\033[31mНе удалось скачать: {e.detail}\033[0m")
        return False
    ok, detail = probe(FALLBACK_MODEL)
    if ok:
        CHAT_MODEL = FALLBACK_MODEL
        print(f"\033[32mТеперь работаю на модели {FALLBACK_MODEL} (она легче).\033[0m")
        return True
    if NUM_GPU != 0 and looks_like_gpu_error(detail):
        NUM_GPU = 0
        print("\033[33mПереключаюсь на процессор...\033[0m")
        ok, _ = probe(FALLBACK_MODEL)
        if ok:
            CHAT_MODEL = FALLBACK_MODEL
            print(f"\033[32mРаботаю на модели {FALLBACK_MODEL} на процессоре.\033[0m")
            return True
    return False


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
        ensure_model(VISION_MODEL)
        path = take_screenshot()
        return ask_vision(path, args["question"], VISION_MODEL, OLLAMA_URL, num_gpu=NUM_GPU)
    return f"Unknown tool: {name}"


def handle_model_error(e: ModelError) -> bool:
    if e.status == 404 or "not found" in e.detail.lower():
        print("\033[33mМодель не скачана, качаю...\033[0m")
        try:
            pull_model(CHAT_MODEL)
            return True
        except ModelError as err:
            print(f"\033[31mНе удалось: {err.detail}\033[0m")
            return False
    if e.status == 500:
        return repair_chat_model(e.detail)
    print(
        f"\033[31mОшибка Ollama ({e.status}): {e.detail}\n"
        f"Проверь версию Ollama и обнови при необходимости: https://ollama.com/download\033[0m"
    )
    return False


def main() -> None:
    enable_windows_colors()
    print("=" * 60)
    print("  Терминальный ИИ-агент  (локальный, бесплатный, через Ollama)")
    print(f"  Модель: {CHAT_MODEL} | Зрение: {VISION_MODEL}")
    print("  Команды: exit / выход — выйти, reset — очистить диалог")
    print("  Чтобы агент двигал мышь: быстро отведи мышь в угол экрана (аварийная остановка)")
    print("=" * 60)

    try:
        requests.get(f"{OLLAMA_URL}/api/tags", timeout=5)
    except requests.ConnectionError:
        print("\033[31mOllama не найдена или не запущена.")
        print("1. Установи с https://ollama.com/download")
        print("2. Запусти приложение Ollama (или команду: ollama serve)\033[0m")
        return

    version = ollama_version()
    print(f"Ollama версии {version}")
    if version < (0, 3, 0):
        print(
            "\033[31mТвоя Ollama слишком старая — она не умеет управлять компьютером (инструменты)."
            "\nОбнови её: скачай новую версию с https://ollama.com/download и установи сверху,"
            "\nзатем запусти агента снова.\033[0m"
        )
        return

    try:
        ensure_model(CHAT_MODEL)
    except ModelError as e:
        print(f"\033[31mОшибка Ollama ({e.status}): {e.detail}\033[0m")
        return

    ok, detail = probe(CHAT_MODEL)
    if not ok:
        print(f"\033[31mМодель {CHAT_MODEL} не работает: {detail}\033[0m")
        if not repair_chat_model(detail):
            print("\033[31mНе получилось запустить модель автоматически.")
            print("Напиши мне (в чат, где получил агента) текст ошибки выше — починю.\033[0m")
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
                print("\033[31mОшибка: Ollama перестала отвечать. Запусти: ollama serve\033[0m")
                break
            except ModelError as e:
                if not handle_model_error(e):
                    break
                try:
                    message = chat(messages)
                except ModelError as e2:
                    print(f"\033[31mОшибка Ollama ({e2.status}): {e2.detail}\033[0m")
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
                preview = ", ".join(f"{k}={v}" for k, v in list(args.items())[:2])
                print(f"\033[35m→ {name}({preview})\033[0m")
                try:
                    result = execute(name, args)
                except Exception as err:
                    result = f"Tool error: {err}"
                messages.append({"role": "tool", "content": str(result), "name": name})
        else:
            print("\033[33mДостигнут лимит шагов на одно сообщение.\033[0m")


if __name__ == "__main__":
    main()
