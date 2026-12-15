import base64
import json
import os
import sys
import threading
import time
import traceback
import uuid

import requests

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
sys.path.insert(0, ROOT)

LOG_FILE = os.path.join(BASE, "aurora_error.log")


def log_error(stage: str, exc: BaseException) -> None:
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {stage}\n")
            f.write(traceback.format_exc())
    except Exception:
        pass


try:
    import webview
except ImportError as e:
    log_error("import webview", e)
    print("=" * 50)
    print("Не удалось загрузить библиотеку pywebview.")
    print("Установи её командой:  pip install pywebview")
    print("Подробности ошибки:", os.path.join(BASE, "aurora_error.log"))
    print("=" * 50)
    try:
        input("Нажми Enter для выхода...")
    except Exception:
        pass
    sys.exit(1)

import agent
from agent import (
    OLLAMA_URL,
    SYSTEM_PROMPT,
    TOOLS,
    ModelError,
    ensure_model,
    execute,
    ollama_version,
    probe,
    repair_chat_model,
)

STORE = os.path.join(BASE, "aurora_chats.json")
MAX_STEPS = 15


def load_store() -> dict:
    if os.path.exists(STORE):
        try:
            with open(STORE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"chats": {}}


STATE = load_store()
STATE.setdefault("chats", {})


def save_store() -> None:
    try:
        with open(STORE, "w", encoding="utf-8") as f:
            json.dump(STATE, f, ensure_ascii=False)
    except Exception:
        pass


def js_str(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def describe_image(image_b64: str, question: str = ""):
    """Спрашивает у vision-модели, что на картинке. (текст | None, причина_ошибки)"""
    prompt = question or "Подробно опиши, что на изображении."
    content, err = _vision_request(image_b64, prompt, agent.VISION_MODEL)
    if content is None:
        fallback = getattr(agent, "VISION_FALLBACK", "")
        if fallback and fallback != agent.VISION_MODEL:
            content, err2 = _vision_request(image_b64, prompt, fallback)
            if content is not None:
                agent.VISION_MODEL = fallback
                return content, ""
            err = err2 or err
    return content, err


def _vision_request(image_b64: str, prompt: str, model: str):
    try:
        ensure_model(model)
    except Exception:
        log_error("vision pull", sys.exc_info()[1])
    try:
        resp = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": model,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt,
                        "images": [image_b64],
                    }
                ],
                "stream": False,
                "options": {"num_ctx": 2048},
                "keep_alive": "30m",
            },
            timeout=600,
        )
        if resp.status_code != 200:
            detail = resp.text[:200]
            log_error("vision", RuntimeError(f"{resp.status_code}: {detail}"))
            return None, f"Ollama {resp.status_code}: {detail}"
        content = resp.json().get("message", {}).get("content", "").strip()
        if not content:
            return None, "модель вернула пустой ответ"
        return content, ""
    except Exception as e:
        log_error("vision", sys.exc_info()[1])
        return None, f"{type(e).__name__}: {e}"


class Api:
    def __init__(self):
        self.window = None
        self.active_chat = None
        self.busy = False
        self.stop_flag = False
        self.confirm_events = {}
        self.maximized = False

    def evaluate(self, code: str) -> None:
        if self.window:
            try:
                self.window.evaluate_js(code)
            except Exception:
                pass

    def sidebar(self) -> None:
        items = sorted(
            STATE["chats"].values(),
            key=lambda c: c.get("updated", 0),
            reverse=True,
        )
        data = [
            {"id": c["id"], "title": c["title"], "active": c["id"] == self.active_chat}
            for c in items
        ]
        self.evaluate(f"Aurora.sidebar({js_str(data)})")

    def status(self):
        try:
            requests.get(f"{OLLAMA_URL}/api/tags", timeout=4)
            version = ollama_version()
            ok = version >= (0, 3, 0)
            return {
                "ollama": True,
                "version": ".".join(map(str, version)),
                "ok": ok,
                "model": agent.CHAT_MODEL,
            }
        except requests.ConnectionError:
            return {"ollama": False}

    def ui_ready(self):
        self.sidebar()
        if self.active_chat and self.active_chat in STATE["chats"]:
            chat = STATE["chats"][self.active_chat]
            self.evaluate(f"Aurora.loadChat({js_str(chat['id'])}, {js_str(chat['messages'])})")
        return {"status": self.status()}

    def new_chat(self):
        self.active_chat = None
        self.evaluate("Aurora.clearArea()")
        self.sidebar()
        return {"ok": True}

    def open_chat(self, cid: str):
        if cid in STATE["chats"]:
            self.active_chat = cid
            chat = STATE["chats"][cid]
            self.evaluate(f"Aurora.loadChat({js_str(cid)}, {js_str(chat['messages'])})")
            self.sidebar()
        return {"ok": True}

    def delete_chat(self, cid: str):
        STATE["chats"].pop(cid, None)
        if self.active_chat == cid:
            self.active_chat = None
            self.evaluate("Aurora.clearArea()")
        save_store()
        self.sidebar()
        return {"ok": True}

    def stop(self):
        self.stop_flag = True
        return {"ok": True}

    def pick_image(self):
        """Диатор выбора картинки с диска -> base64 для фронтенда."""
        try:
            if not self.window:
                return {"ok": False, "error": "Окно ещё не готово"}
            result = self.window.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=(
                    "Изображения (*.png;*.jpg;*.jpeg;*.gif;*.webp;*.bmp)",
                    "Все файлы (*.*)",
                ),
            )
            if not result:
                return {"ok": False, "error": ""}
            path = result[0] if isinstance(result, (list, tuple)) else result
            with open(path, "rb") as f:
                raw = f.read()
            if len(raw) > 8 * 1024 * 1024:
                return {"ok": False, "error": "Картинка слишком большая (нужно меньше 8 МБ)"}
            return {
                "ok": True,
                "name": os.path.basename(str(path)),
                "b64": base64.b64encode(raw).decode("ascii"),
            }
        except Exception:
            log_error("pick_image", sys.exc_info()[1])
            return {"ok": False, "error": "Не получилось открыть файл"}

    def send(self, cid, text: str, image_b64=None):
        if self.busy:
            return {"ok": False, "error": "Агент уже занят"}
        text = (text or "").strip()
        if not text and not image_b64:
            return {"ok": False, "error": "Пустое сообщение"}
        if cid == "new" or cid is None:
            cid = uuid.uuid4().hex
            STATE["chats"][cid] = {
                "id": cid,
                "title": (text[:40] + ("…" if len(text) > 40 else "")),
                "messages": [],
                "updated": time.time(),
            }
            self.active_chat = cid
        threading.Thread(
            target=self._generate_safe, args=(cid, text, image_b64), daemon=True
        ).start()
        return {"ok": True, "chatId": cid}

    def _emit(self, event: str, *args) -> None:
        parts = ", ".join(js_str(a) for a in args)
        self.evaluate(f"Aurora.{event}({parts})")

    def _generate_safe(self, cid: str, text: str, image_b64=None) -> None:
        try:
            self._generate(cid, text, image_b64)
        except Exception:
            log_error("generate", sys.exc_info()[1])
            self._emit("assistant", cid, "✗ Внутренняя ошибка — подробности в desktop/aurora_error.log")
        finally:
            self.busy = False
            self._emit("busy", cid, False)

    def _generate(self, cid: str, text: str, image_b64=None) -> None:
        chat = STATE["chats"][cid]
        self.busy = True
        self.stop_flag = False
        self._emit("busy", cid, True)
        if image_b64:
            self._emit(
                "assistant",
                cid,
                "👀 Смотрю на картинку… (в первый раз докачаю модель зрения — это пару минут, дальше быстро)",
            )
            desc, err = describe_image(image_b64, text)
            if desc:
                text = (text + "\n\n" if text else "") + (
                    "[Пользователь приложил изображение. Вот что на нём: " + desc + "]"
                )
            else:
                text = (text + "\n\n" if text else "") + (
                    "[Пользователь приложил изображение, но не получилось его разобрать: "
                    + (err or "неизвестная причина")
                    + ". Извинись и попроси описать картинку словами.]"
                )
        chat["messages"].append({"role": "user", "content": text})
        chat["updated"] = time.time()
        save_store()
        self.sidebar()

        for _ in range(MAX_STEPS):
            if self.stop_flag:
                self._emit("assistant", cid, "⏹ Остановлено пользователем.")
                break
            assistant_msg, error = self._stream_round(cid)
            if error is not None:
                if agent.handle_model_error(error):
                    assistant_msg, error = self._stream_round(cid)
                if error is not None:
                    self._emit("assistant", cid, f"✗ Ошибка Ollama ({error.status}): {error.detail}")
                    break
            if assistant_msg is None:
                break
            chat["messages"].append(assistant_msg)
            tool_calls = assistant_msg.get("tool_calls") or []
            if not tool_calls:
                break
            for call in tool_calls:
                fn = call.get("function", {})
                name = fn.get("name", "?")
                args = fn.get("arguments") or {}
                preview = ", ".join(f"{k}={v}" for k, v in list(args.items())[:3])
                self._emit("tool", cid, name, preview)
                try:
                    result = execute(name, args)
                except Exception as err:
                    result = f"Tool error: {err}"
                self._emit("toolResult", cid, str(result)[:600])
                chat["messages"].append({"role": "tool", "content": str(result), "name": name})
            chat["updated"] = time.time()
            save_store()
        else:
            self._emit("assistant", cid, "⚠ Достигнут лимит шагов на одно сообщение.")
        chat["updated"] = time.time()
        save_store()
        self.sidebar()

    def _stream_round(self, cid: str):
        chat = STATE["chats"][cid]
        options = {"num_ctx": 4096}
        if agent.NUM_GPU is not None:
            options["num_gpu"] = agent.NUM_GPU
        payload = {
            "model": agent.CHAT_MODEL,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + chat["messages"],
            "tools": TOOLS,
            "stream": True,
            "options": options,
            "keep_alive": "30m",
        }
        content_parts = []
        tool_calls = []
        last_flush = time.time()
        try:
            resp = requests.post(f"{OLLAMA_URL}/api/chat", json=payload, stream=True, timeout=600)
            if resp.status_code != 200:
                try:
                    detail = resp.json().get("error", "")
                except Exception:
                    detail = ""
                return None, ModelError(resp.status_code, detail or resp.text[:300])
            for line in resp.iter_lines():
                if self.stop_flag:
                    break
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except Exception:
                    continue
                if "error" in data:
                    return None, ModelError(500, data["error"])
                msg = data.get("message") or {}
                delta = msg.get("content") or ""
                if delta:
                    content_parts.append(delta)
                    now = time.time()
                    if now - last_flush > 0.06:
                        self._emit("delta", cid, delta)
                        last_flush = now
                if msg.get("tool_calls"):
                    tool_calls = msg["tool_calls"]
                if data.get("done"):
                    break
        except requests.ConnectionError:
            return None, ModelError(500, "Ollama перестала отвечать (connection refused)")
        except Exception as e:
            return None, ModelError(500, f"{type(e).__name__}: {e}")
        if content_parts:
            self._emit("delta", cid, "".join(content_parts))
        message = {"role": "assistant", "content": "".join(content_parts)}
        if tool_calls:
            message["tool_calls"] = tool_calls
        return message, None

    def confirm_resolve(self, rid: str, value: bool):
        entry = self.confirm_events.get(rid)
        if entry:
            entry["result"] = bool(value)
            entry["ev"].set()
        return {"ok": True}

    def win_minimize(self):
        if self.window:
            self.window.minimize()
        return {"ok": True}

    def win_maximize(self):
        if self.window:
            if self.maximized:
                self.window.restore()
                self.maximized = False
            else:
                self.window.maximize()
                self.maximized = True
        return {"ok": True}

    def win_close(self):
        if self.window:
            self.window.destroy()
        return {"ok": True}


API = Api()


def gui_confirm(text: str) -> bool:
    rid = uuid.uuid4().hex
    entry = {"ev": threading.Event(), "result": False}
    API.confirm_events[rid] = entry
    API._emit("confirm", rid, text)
    entry["ev"].wait(180)
    API.confirm_events.pop(rid, None)
    return entry["result"]


agent.confirm = gui_confirm


def read_ui() -> str:
    with open(os.path.join(BASE, "ui.html"), "r", encoding="utf-8") as f:
        return f.read()


def _note(text: str) -> None:
    API._emit("status", {"ollama": True, "ok": True, "note": text})


def warmup() -> None:
    # Ollama могла ещё запускаться — ждём до ~20 сек
    for _ in range(10):
        try:
            requests.get(f"{OLLAMA_URL}/api/tags", timeout=4)
            break
        except requests.ConnectionError:
            time.sleep(2)
    else:
        return
    if agent.NUM_GPU == 0 and agent.CHAT_MODEL not in agent.CHEAP_MODELS:
        agent.CHAT_MODEL = agent.FALLBACK_MODEL
        agent.TUNED = True
        agent.save_config()
        _note("Видеокарты нет — сразу включаю модель полегче")
    upgraded = agent.maybe_upgrade_tiny_model()
    if upgraded:
        _note("Обновила модель на покачественнее: " + upgraded)
    elif agent.TUNED:
        _note("Загружаю модель — почти готово")
    else:
        _note("Загружаю модель — это до минуты, дальше будет быстрее")
    try:
        ensure_model(agent.CHAT_MODEL)
    except ModelError:
        pass
    ok, detail = probe(agent.CHAT_MODEL)
    if not ok:
        _note("Настраиваю модель под твой ПК — это один раз, потом запомню")
        repair_chat_model(detail)
    elif not agent.TUNED:
        switched = agent.tune_for_speed()
        if switched:
            print(f"[Аврора] переключилась на {switched} — на этом ПК она заметно быстрее")
    API._emit("status", API.status())


def main() -> None:
    try:
        window = webview.create_window(
            "Аврора — ИИ-агент",
            html=read_ui(),
            js_api=API,
            width=1150,
            height=740,
            min_size=(840, 560),
            frameless=True,
            easy_drag=False,
            background_color="#0b0b10",
        )
        API.window = window
        threading.Thread(target=warmup, daemon=True).start()
        webview.start(debug=False)
    except Exception:
        log_error("webview start", sys.exc_info()[1])
        err = sys.exc_info()[1]
        print("=" * 50)
        print("Аврора не смогла запуститься. Причина:")
        print(f"{type(err).__name__}: {err}")
        if "webview2" in str(err).lower() or "corewebview2" in str(err).lower():
            print()
            print("Нужен Microsoft WebView2 Runtime.")
            print("Скачай: https://developer.microsoft.com/microsoft-edge/webview2/")
        print("Полный отчёт:", LOG_FILE)
        print("=" * 50)
        try:
            input("Нажми Enter для выхода...")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
