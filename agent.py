import json
import os
import re
import sys
import time

import requests

import ui
from ui import DIM, RESET
from tools import (
    ask_vision,
    focus_window,
    list_dir,
    list_windows,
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
    window_action,
)

try:
    import readline
except ImportError:
    pass

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
CHAT_MODEL = os.environ.get("AGENT_MODEL", "qwen2.5:7b")
VISION_MODEL = os.environ.get("AGENT_VISION_MODEL", "qwen2.5vl:3b")
VISION_FALLBACK = "moondream"
FALLBACK_MODEL = "qwen2.5:3b"
CHEAP_MODELS = ("qwen2.5:3b", "qwen2.5:1.5b")  # 0.5b не берём: пишет коряво
OOM_MODELS = ("qwen2.5:3b", "qwen2.5:1.5b", "qwen2.5:0.5b")  # последний шанс при нехватке памяти
MIN_TPS = 3.0
CONFIRM_COMMANDS = "--yes" not in sys.argv

NUM_GPU = None

# --- Запоминание подобранного железа/модели между запусками ---
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aurora_config.json")


def _load_config() -> dict:
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config() -> None:
    """Сохраняет выбранную модель и режим (CPU/GPU), чтобы не подбирать заново."""
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"num_gpu": NUM_GPU, "chat_model": CHAT_MODEL, "tuned": TUNED}, f)
    except Exception:
        pass


TUNED = False

_CFG = _load_config()
if isinstance(_CFG.get("num_gpu"), int):
    NUM_GPU = _CFG["num_gpu"]
if _CFG.get("chat_model"):
    CHAT_MODEL = _CFG["chat_model"]
TUNED = bool(_CFG.get("tuned"))
# На слабых ПК (без видеокарты) сразу берём компактную модель зрения,
# чтобы она влезала в память рядом с чат-моделью
if NUM_GPU == 0 and VISION_MODEL == "qwen2.5vl:3b":
    VISION_MODEL = "moondream"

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
            "description": "Type text into the currently FOCUSED window. Make sure the right window is focused first (click on it with mouse_click)",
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
            "description": "Click the mouse, optionally at coordinates. Buttons: left, right, middle. Use clicks=2 for double click. Clicking also FOCUSES the window under the cursor",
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
            "name": "wait_seconds",
            "description": "Wait/pause N seconds. ALWAYS use after open_app to let the program load before interacting with it",
            "parameters": {
                "type": "object",
                "properties": {"seconds": {"type": "integer", "description": "How long to wait, 1-10"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "look_at_screen",
            "description": "Take a screenshot of the current screen and describe/analyze what is visible. Returns element positions in pixel coordinates. Use this whenever you need to see the screen or find where to click",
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
            "name": "list_windows",
            "description": "List all currently open application windows with titles and process IDs. Use this to find an already-open app instead of opening a new one",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "focus_window",
            "description": "Bring an already-open application window to the front and focus it by part of its title. PREFER THIS over open_app when the app is already open",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Part of the window title, e.g. 'YouTube - Google Chrome' or 'Notepad'",
                    }
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "window_action",
            "description": "Minimize, maximize or close an already-open window by part of its title",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Part of the window title"},
                    "action": {
                        "type": "string",
                        "enum": ["minimize", "maximize", "close"],
                    },
                },
                "required": ["title", "action"],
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
    "and read files. The user speaks Russian - always answer in Russian unless asked otherwise.\n"
    "WORKFLOW RULES:\n"
    "1. Keyboard and mouse input goes to the FOCUSED window. Before typing or pressing keys, "
    "first focus the target window: use focus_window (or mouse_click on it), then verify with "
    "look_at_screen that the right window is active.\n"
    "2. If the app the user mentions is already open, do NOT open it again: use list_windows to "
    "find it and focus_window to switch to it. Only use open_app when the app is really closed.\n"
    "3. After open_app always call wait_seconds (2-3) before interacting with the new window.\n"
    "4. Before clicking anything, call look_at_screen to see the current state and get pixel "
    "coordinates of elements. Coordinates in look_at_screen results are real screen pixels.\n"
    "5. After your actions, call look_at_screen again to verify the result before telling the user it worked.\n"
    "6. Do one small step at a time.\n"
    "7. Never do destructive things (deleting files, formatting, shutting down) unless the user "
    "explicitly asked for exactly that.\n"
    "8. Write short, clear and grammatical Russian. No rambling, no repeating yourself. "
    "When you write code, always put it in a fenced block with the language, e.g. ```html ... ```."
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


def _to_int(value, default=0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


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
    ui.info(f"скачиваю модель {model}, это нужно один раз...")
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
    print()
    ui.success(f"модель {model} готова")


def ensure_model(model: str) -> None:
    if not model_exists(model):
        pull_model(model)


def chat(messages: list, model: str = None, with_tools: bool = True, max_tokens: int = None) -> dict:
    options = {"num_ctx": 4096}
    if NUM_GPU is not None:
        options["num_gpu"] = NUM_GPU
    if max_tokens is not None:
        options["num_predict"] = max_tokens
    payload = {
        "model": model or CHAT_MODEL,
        "messages": messages,
        "stream": False,
        "options": options,
        "keep_alive": "30m",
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
        chat(
            [{"role": "user", "content": "Say OK"}],
            model=model,
            with_tools=True,
            max_tokens=12,
        )
        return True, ""
    except ModelError as e:
        return False, e.detail


def probe_speed(model: str, max_tokens: int = 24):
    options = {"num_ctx": 4096, "num_predict": max_tokens}
    if NUM_GPU is not None:
        options["num_gpu"] = NUM_GPU
    try:
        resp = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": model,
                "messages": [{"role": "user", "content": "Сколько будет 2+2? Ответь одним числом."}],
                "stream": False,
                "options": options,
                "keep_alive": "30m",
            },
            timeout=600,
        )
        if resp.status_code != 200:
            try:
                detail = resp.json().get("error", "")
            except Exception:
                detail = ""
            return False, detail or resp.text[:300], None
        data = resp.json()
        ec = data.get("eval_count")
        ed = data.get("eval_duration")
        tps = round(ec / (ed / 1e9), 1) if ec and ed else None
        return True, "", tps
    except ModelError as e:
        return False, e.detail, None
    except Exception as e:
        return False, f"{type(e).__name__}: {e}", None


def tune_for_speed():
    """Returns the name of the faster model if switched, else None."""
    global CHAT_MODEL, TUNED
    ok, detail, tps = probe_speed(CHAT_MODEL)
    if not ok:
        return None
    if tps is None or tps >= MIN_TPS:
        return None
    print(f"\033[33mМодель {CHAT_MODEL} даёт только {tps} слов/сек на этом ПК — ищу быстрее...\033[0m")
    for cheap in CHEAP_MODELS:
        if cheap == CHAT_MODEL:
            continue
        try:
            ensure_model(cheap)
        except ModelError:
            continue
        ok2, _d, tps2 = probe_speed(cheap)
        if ok2 and tps2 and tps2 >= tps * 1.4:
            CHAT_MODEL = cheap
            TUNED = True
            save_config()
            return cheap
    return None


def maybe_upgrade_tiny_model():
    """Если работает крошечная 0.5b (корявые тексты) — пробуем поставить 1.5b.
    Возвращает имя новой модели или None."""
    global CHAT_MODEL, TUNED
    if CHAT_MODEL != "qwen2.5:0.5b":
        return None
    try:
        ensure_model("qwen2.5:1.5b")
    except ModelError:
        return None
    ok, _d = probe("qwen2.5:1.5b")
    if not ok:
        return None
    CHAT_MODEL = "qwen2.5:1.5b"
    TUNED = True
    save_config()
    return CHAT_MODEL


def looks_like_gpu_error(detail: str) -> bool:
    low = detail.lower()
    return any(w in low for w in GPU_ERROR_WORDS)


OOM_WORDS = (
    "failed to allocate",
    "unable to allocate",
    "out of memory",
    "not enough memory",
    "memory required",
)


def looks_like_oom(detail: str) -> bool:
    low = (detail or "").lower()
    return any(w in low for w in OOM_WORDS)


def repair_chat_model(last_detail: str = "") -> bool:
    global NUM_GPU, CHAT_MODEL, TUNED

    if NUM_GPU != 0 and last_detail and looks_like_gpu_error(last_detail):
        ui.warn("Проблема с видеокартой. Переключаюсь на процессор (медленнее, но надёжно)...")
        NUM_GPU = 0
        save_config()
        ok, detail = probe(CHAT_MODEL)
        if ok:
            ui.success("Модель работает на процессоре")
            return True
        last_detail = detail

    if last_detail and looks_like_oom(last_detail):
        ui.warn("Твоему ПК не хватило памяти для этой модели. Перехожу на поменьше...")
        for model in OOM_MODELS:
            if model == CHAT_MODEL:
                continue
            try:
                ensure_model(model)
            except ModelError as e:
                ui.error(f"{model}: не удалось скачать ({e.detail})")
                continue
            ok, _d = probe(model)
            if ok:
                CHAT_MODEL = model
                TUNED = True
                save_config()
                ui.success(f"Работаю на модели {model} — она влезает в твою память")
                return True
        ui.error("Даже самая маленькая модель не поместилась в память.")
        ui.info("Закрой лишние программы (браузер, игры) и попробуй снова.")
        return False

    ui.warn("Перекачиваю модель заново...")
    try:
        pull_model(CHAT_MODEL)
    except ModelError as e:
        ui.error(f"не удалось скачать: {e.detail}")

    ok, detail = probe(CHAT_MODEL)
    if ok:
        return True
    if NUM_GPU != 0 and looks_like_gpu_error(detail):
        NUM_GPU = 0
        ui.warn("Переключаюсь на процессор...")
        ok, detail = probe(CHAT_MODEL)
        if ok:
            ui.success("Модель работает на процессоре")
            return True

    ui.warn(f"Пробую модель поменьше: {FALLBACK_MODEL}")
    try:
        ensure_model(FALLBACK_MODEL)
    except ModelError as e:
        ui.error(f"не удалось скачать: {e.detail}")
        return False
    ok, detail = probe(FALLBACK_MODEL)
    if ok:
        CHAT_MODEL = FALLBACK_MODEL
        TUNED = True
        save_config()
        ui.success(f"Работаю на модели {FALLBACK_MODEL} (она легче)")
        return True
    if NUM_GPU != 0 and looks_like_gpu_error(detail):
        NUM_GPU = 0
        ui.warn("Переключаюсь на процессор...")
        ok, _ = probe(FALLBACK_MODEL)
        if ok:
            CHAT_MODEL = FALLBACK_MODEL
            TUNED = True
            save_config()
            ui.success(f"Работаю на модели {FALLBACK_MODEL} на процессоре")
            return True
    return False


def confirm(text: str) -> bool:
    print(f"\n{ui.YELLOW}[ТРЕБУЕТСЯ ПОДТВЕРЖДЕНИЕ]{ui.RESET} {text}")
    try:
        answer = input("Выполнить? [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("y", "yes", "д", "да")


def execute(name: str, args: dict) -> str:
    args = args or {}
    def need(label):
        return f"ERROR: не указано '{label}'. Повтори вызов инструмента {name} и обязательно заполни этот параметр."
    if name == "open_app":
        target = args.get("target") or args.get("app") or args.get("name") or args.get("url") or args.get("program")
        if not target:
            return need("target")
        return open_app(str(target))
    if name == "run_command":
        cmd = args.get("command") or args.get("cmd") or ""
        if not cmd:
            return need("command")
        if any(d in cmd.lower() for d in DANGEROUS):
            return "BLOCKED: this command is too dangerous and will not be executed."
        if CONFIRM_COMMANDS and not confirm(cmd):
            return "User declined this command. Ask what to do instead."
        return run_command(cmd, _to_int(args.get("timeout"), 30))
    if name == "type_text":
        text = args.get("text") or args.get("content") or ""
        if not text:
            return need("text")
        return type_text(str(text))
    if name == "press_keys":
        keys = args.get("keys") or args.get("key") or ""
        if not keys:
            return need("keys")
        return press_keys(str(keys))
    if name == "mouse_move":
        x = args.get("x"); y = args.get("y")
        if x is None or y is None:
            return need("x и y (координаты пикселей)")
        return mouse_move(_to_int(x), _to_int(y))
    if name == "mouse_click":
        return mouse_click(
            _to_int(args.get("x")) if args.get("x") is not None else None,
            _to_int(args.get("y")) if args.get("y") is not None else None,
            args.get("button", "left"),
            _to_int(args.get("clicks"), 1),
        )
    if name == "scroll":
        amount = args.get("amount") or args.get("delta")
        if amount is None:
            return need("amount")
        return scroll(_to_int(amount))
    if name == "wait_seconds":
        seconds = min(max(_to_int(args.get("seconds"), 2), 1), 10)
        time.sleep(seconds)
        return f"Waited {seconds}s"
    if name == "screen_size":
        return screen_size()
    if name == "list_windows":
        return list_windows()
    if name == "focus_window":
        title = args.get("title") or args.get("window") or args.get("name") or ""
        if not title:
            return need("title (точное название окна из list_windows)")
        return focus_window(str(title))
    if name == "window_action":
        title = args.get("title") or args.get("window") or ""
        if not title:
            return need("title (точное название окна из list_windows)")
        return window_action(str(title), str(args.get("action", "focus")))
    if name == "list_dir":
        return list_dir(args.get("path", "."))
    if name == "read_file":
        path = args.get("path") or args.get("file") or ""
        if not path:
            return need("path")
        return read_file(str(path))
    if name == "look_at_screen":
        return look_at_screen(str(args.get("question") or "Что сейчас на экране?"))
    return f"Unknown tool: {name}"


def look_at_screen(question: str) -> str:
    global VISION_MODEL
    ensure_model(VISION_MODEL)
    path = take_screenshot()
    question = (
        f"{question}\n"
        "Report exact pixel coordinates (x, y) of any element positions you mention. "
        "The screenshot is the full screen at native resolution."
    )
    try:
        return ask_vision(path, question, VISION_MODEL, OLLAMA_URL, num_gpu=NUM_GPU)
    except Exception:
        ui.warn(f"Модель зрения {VISION_MODEL} не сработала, пробую {VISION_FALLBACK}...")
        ensure_model(VISION_FALLBACK)
        result = ask_vision(path, question, VISION_FALLBACK, OLLAMA_URL, num_gpu=NUM_GPU)
        VISION_MODEL = VISION_FALLBACK
        return result


def handle_model_error(e: ModelError) -> bool:
    if e.status == 404 or "not found" in e.detail.lower():
        ui.warn("Модель не скачана, качаю...")
        try:
            pull_model(CHAT_MODEL)
            return True
        except ModelError as err:
            ui.error(f"не удалось: {err.detail}")
            return False
    if e.status == 500:
        return repair_chat_model(e.detail)
    ui.error(f"Ошибка Ollama ({e.status}): {e.detail}")
    ui.info("проверь версию Ollama: https://ollama.com/download")
    return False


def main() -> None:
    global CHAT_MODEL, TUNED
    print()
    if NUM_GPU == 0 and CHAT_MODEL not in CHEAP_MODELS:
        CHAT_MODEL = FALLBACK_MODEL
        TUNED = True
        save_config()
        ui.info("Видеокарты нет — сразу включаю модель полегче, чтобы отвечала шустрее")
    upgraded = maybe_upgrade_tiny_model()
    if upgraded:
        ui.info(f"Обновил модель на {upgraded} — она пишет заметно грамотнее")
    ui.banner(CHAT_MODEL, VISION_MODEL)

    try:
        requests.get(f"{OLLAMA_URL}/api/tags", timeout=5)
    except requests.ConnectionError:
        ui.error("Ollama не найдена или не запущена")
        ui.info("1. Установи с https://ollama.com/download")
        ui.info("2. Запусти приложение Ollama (или команду: ollama serve)")
        return

    version = ollama_version()
    ui.info(f"Ollama версии {'.'.join(map(str, version))}")
    if version < (0, 3, 0):
        ui.error("Твоя Ollama слишком старая — она не умеет управлять компьютером.")
        ui.info("Обнови её с https://ollama.com/download и запусти агента снова.")
        return

    try:
        ensure_model(CHAT_MODEL)
    except ModelError as e:
        ui.error(f"Ошибка Ollama ({e.status}): {e.detail}")
        return

    with ui.Spinner("Проверяю модель"):
        ok, detail = probe(CHAT_MODEL)
    if ok and not TUNED:
        switched = tune_for_speed()
        if switched:
            ui.success(f"Переключился на {switched} — на твоём ПК она заметно быстрее")
    else:
        ui.error(f"Модель {CHAT_MODEL} не работает: {detail}")
        if not repair_chat_model(detail):
            ui.error("Не получилось запустить модель автоматически.")
            ui.info("Пришли мне текст ошибки выше — починю.")
            return

    ui.success("Агент готов. Напиши, что сделать — например: «открой YouTube и включи первое видео»")
    ui.info("↑/↓ история ввода   \\ в конце строки — перенос   help — команды")

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    while True:
        try:
            user_input = ui.user_prompt()
        except (KeyboardInterrupt, EOFError):
            print(f"\n{DIM}Пока!{RESET}")
            break
        if not user_input:
            continue
        if user_input.lower() in ("exit", "quit", "выход"):
            print(f"{DIM}Пока!{RESET}")
            break
        if user_input.lower() == "reset":
            messages = [{"role": "system", "content": SYSTEM_PROMPT}]
            ui.success("Диалог очищен")
            continue
        if user_input.lower() in ("help", "помощь"):
            print(f"""  {DIM}Команды:{RESET}
  {DIM}  exit / выход — завершить агента{RESET}
  {DIM}  reset — очистить историю диалога (модель забудет переписку){RESET}
  {DIM}  help — показать эту справку{RESET}
  {DIM}  \\ в конце строки — многострочный ввод{RESET}
  {DIM}  ↑/↓ — история введённых сообщений{RESET}
  {DIM}  Ctrl+C — прервать текущее действие агента{RESET}
  {DIM}Что агент умеет:{RESET}
  {DIM}  управлять окнами (список, фокус, свернуть/развернуть/закрыть),{RESET}
  {DIM}  мышью и клавиатурой, видеть экран со скриншота,{RESET}
  {DIM}  открывать сайты и программы, запускать команды терминала{RESET}""")
            continue

        messages.append({"role": "user", "content": user_input})

        for _ in range(15):
            try:
                with ui.Spinner("Думаю"):
                    message = chat(messages)
            except requests.ConnectionError:
                ui.error("Ollama перестала отвечать. Запусти: ollama serve")
                break
            except ModelError as e:
                if not handle_model_error(e):
                    break
                try:
                    with ui.Spinner("Пробую снова"):
                        message = chat(messages)
                except ModelError as e2:
                    ui.error(f"Ошибка Ollama ({e2.status}): {e2.detail}")
                    break

            messages.append(message)

            tool_calls = message.get("tool_calls")
            if not tool_calls:
                content = message.get("content", "").strip()
                if content:
                    ui.agent_text(content)
                break

            for call in tool_calls:
                fn = call["function"]
                name = fn["name"]
                args = fn.get("arguments") or {}
                preview = ", ".join(f"{k}={v}" for k, v in list(args.items())[:3])
                ui.tool_call(name, preview)
                try:
                    with ui.Spinner(f"Выполняю {name}"):
                        result = execute(name, args)
                except KeyboardInterrupt:
                    result = "Interrupted by user"
                except Exception as err:
                    result = f"Tool error: {err}"
                ui.tool_result(result)
                messages.append({"role": "tool", "content": str(result), "name": name})
        else:
            ui.warn("Достигнут лимит шагов на одно сообщение.")


if __name__ == "__main__":
    main()
