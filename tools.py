import base64
import os
import platform
import shutil
import subprocess
import tempfile
import time

import pyautogui
import pyperclip
import requests

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0.1

SYSTEM = platform.system()


def open_app(target: str) -> str:
    target = target.strip()
    try:
        if SYSTEM == "Windows":
            try:
                os.startfile(target)
                return f"Opened: {target}"
            except OSError:
                subprocess.Popen(["cmd", "/c", "start", "", target], shell=False)
                return f"Opened via cmd: {target}"
        elif SYSTEM == "Darwin":
            subprocess.Popen(["open", target])
            return f"Opened: {target}"
        else:
            subprocess.Popen(["xdg-open", target])
            return f"Opened: {target}"
    except Exception as e:
        return (
            f"ERROR: не смог открыть '{target}' ({type(e).__name__}). "
            "Попробуй другое имя (например 'chrome', 'explorer', 'notepad') "
            "или полный путь к файлу."
        )


def run_command(command: str, timeout: int = 30) -> str:
    result = subprocess.run(
        command,
        shell=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    output = (result.stdout or "") + (result.stderr or "")
    output = output.strip()[:8000]
    return f"exit_code={result.returncode}\n{output or '(no output)'}"


def type_text(text: str) -> str:
    if text.isascii():
        pyautogui.typewrite(text, interval=0.02)
    else:
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
    return f"Typed {len(text)} characters"


def press_keys(keys: str) -> str:
    combo = [k.strip().lower() for k in keys.split("+") if k.strip()]
    if len(combo) == 1:
        pyautogui.press(combo[0])
    else:
        pyautogui.hotkey(*combo)
    return f"Pressed: {keys}"


def mouse_move(x: int, y: int) -> str:
    pyautogui.moveTo(int(x), int(y), duration=0.2)
    return f"Mouse moved to ({x}, {y})"


def mouse_click(x: int = None, y: int = None, button: str = "left", clicks: int = 1) -> str:
    if x is not None and y is not None:
        pyautogui.moveTo(int(x), int(y), duration=0.2)
    pyautogui.click(button=button, clicks=int(clicks))
    pos = pyautogui.position()
    return f"Clicked {button} at ({pos.x}, {pos.y})"


def scroll(amount: int) -> str:
    pyautogui.scroll(int(amount))
    return f"Scrolled {amount}"


def take_screenshot() -> str:
    img = pyautogui.screenshot()
    path = os.path.join(tempfile.gettempdir(), "ai_agent_screenshot.png")
    img.save(path)
    return path


def screen_size() -> str:
    w, h = pyautogui.size()
    return f"{w}x{h}"


def list_windows() -> str:
    if SYSTEM == "Windows":
        return run_command(
            'powershell -NoProfile -Command "Get-Process | Where-Object {$_.MainWindowTitle} '
            '| Sort-Object ProcessName | Select-Object Id,ProcessName,MainWindowTitle '
            '| Format-Table -AutoSize | Out-String -Width 220"',
            30,
        )
    if SYSTEM == "Darwin":
        return run_command(
            'osascript -e \'tell application "System Events" to get name of (processes where background only is false)\'',
            30,
        )
    if shutil.which("wmctrl"):
        return run_command("wmctrl -l", 15)
    return "Need wmctrl to list windows: sudo apt install wmctrl xdotool"


def focus_window(title: str) -> str:
    title = title.strip()
    if not title:
        return "Empty window title"
    if SYSTEM == "Windows":
        esc = title.replace("'", "''").replace("*", "")
        script = (
            "$p = Get-Process | Where-Object { $_.MainWindowTitle -like '*" + esc + "*' } | Select-Object -First 1; "
            "if (-not $p) { Write-Output 'NOTFOUND' } "
            "else { $ws = New-Object -ComObject WScript.Shell; "
            "if ($ws.AppActivate($p.Id)) { Write-Output ('FOCUSED: ' + $p.MainWindowTitle) } "
            "else { Write-Output 'FAILED' } }"
        )
        return run_command(f'powershell -NoProfile -Command "{script}"', 30)
    if SYSTEM == "Darwin":
        return run_command(f'osascript -e \'tell application "{title}" to activate\'', 15)
    if shutil.which("wmctrl"):
        return run_command(f"wmctrl -a '{title}'", 15)
    return "Need wmctrl to focus windows: sudo apt install wmctrl xdotool"


def window_action(title: str, action: str) -> str:
    action = action.lower()
    if action == "focus":
        return focus_window(title)
    if SYSTEM == "Darwin" and action == "close":
        return run_command(f'osascript -e \'tell application "{title}" to quit\'', 15)
    focus_result = focus_window(title)
    if "notfound" in focus_result.lower():
        return f"Window not found: {title}"
    time.sleep(0.4)
    if action == "close":
        if SYSTEM == "Windows":
            pyautogui.hotkey("alt", "f4")
            return f"Closed window: {title}"
        if shutil.which("xdotool"):
            return run_command("xdotool key alt+F4", 10)
        return "Need xdotool on linux"
    if action == "minimize":
        pyautogui.hotkey("win", "down")
        time.sleep(0.2)
        pyautogui.hotkey("win", "down")
        return f"Minimized: {title}"
    if action == "maximize":
        pyautogui.hotkey("win", "up")
        return f"Maximized: {title}"
    return f"Unknown action: {action}"


def list_dir(path: str = ".") -> str:
    entries = os.listdir(path)
    result = []
    for name in sorted(entries)[:200]:
        full = os.path.join(path, name)
        kind = "dir" if os.path.isdir(full) else "file"
        result.append(f"{kind}: {name}")
    return "\n".join(result) or "(empty)"


def read_file(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()[:8000]


def ask_vision(image_path: str, question: str, model: str, ollama_url: str, num_gpu=None) -> str:
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    options = {"num_ctx": 2048}
    if num_gpu is not None:
        options["num_gpu"] = num_gpu
    resp = requests.post(
        f"{ollama_url}/api/chat",
        json={
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": question,
                    "images": [b64],
                }
            ],
            "stream": False,
            "options": options,
        },
        timeout=600,
    )
    resp.raise_for_status()
    return resp.json()["message"]["content"]
