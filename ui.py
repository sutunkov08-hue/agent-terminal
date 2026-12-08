import itertools
import os
import shutil
import sys
import threading
import time

RESET = "\033[0m"
DIM = "\033[2m"
BOLD = "\033[1m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
MAGENTA = "\033[35m"


def _enable_windows_colors():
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


_enable_windows_colors()


def banner(chat_model: str, vision_model: str) -> None:
    print(f"""{CYAN}╭───────────────────────────────────────────────╮{RESET}
{CYAN}│{RESET} {BOLD}✻ Терминальный ИИ-агент{RESET}                            {CYAN}│{RESET}
{CYAN}│{RESET}   локальный, бесплатный, управляет компьютером       {CYAN}│{RESET}
{CYAN}╰───────────────────────────────────────────────╯{RESET}
  {DIM}Модель:{RESET}  {chat_model}
  {DIM}Зрение:{RESET}  {vision_model}
  {DIM}Выход:{RESET} exit   {DIM}Сброс диалога:{RESET} reset   {DIM}Стоп:{RESET} Ctrl+C""")


def user_prompt() -> str:
    lines = []
    while True:
        try:
            if not lines:
                line = input(f"\n{BOLD}{CYAN}❯{RESET} ")
            else:
                line = input(f"{CYAN}…{RESET} ")
        except (KeyboardInterrupt, EOFError):
            raise
        if line.rstrip().endswith("\\"):
            lines.append(line.rstrip()[:-1])
            continue
        lines.append(line)
        break
    return "\n".join(lines).strip()


def agent_text(text: str) -> None:
    print(f"\n{GREEN}⏺{RESET} {text}")


def info(text: str) -> None:
    print(f"{DIM}  {text}{RESET}")


def tool_call(name: str, preview: str) -> None:
    args = f"({preview})" if preview else ""
    print(f"  {MAGENTA}⏺{RESET} {CYAN}{name}{RESET}{DIM}{args}{RESET}")


def tool_result(result: str) -> None:
    text = str(result).strip()
    low = text.lower()
    if low.startswith("tool error") or low.startswith("blocked") or "failsafe" in low:
        color = RED
    else:
        color = DIM
    lines = text.splitlines()[:3]
    for line in lines:
        print(f"    {color}↳ {line[:120]}{RESET}")
    if len(text.splitlines()) > 3:
        print(f"    {DIM}↳ ...{RESET}")


def error(text: str) -> None:
    print(f"\n{RED}✗ {text}{RESET}")


def success(text: str) -> None:
    print(f"{GREEN}✓ {text}{RESET}")


def warn(text: str) -> None:
    print(f"{YELLOW}⚠ {text}{RESET}")


class Spinner:
    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

    def __init__(self, text: str = "Думаю"):
        self.text = text
        self._stop = threading.Event()
        self._thread = None

    def _spin(self):
        started = time.time()
        for frame in itertools.cycle(self.FRAMES):
            elapsed = int(time.time() - started)
            sys.stdout.write(f"\r{CYAN}{frame}{RESET} {self.text}{DIM} ({elapsed}s){RESET}  ")
            sys.stdout.flush()
            if self._stop.wait(0.1):
                break

    def __enter__(self):
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()
        sys.stdout.write("\r" + " " * (len(self.text) + 30) + "\r")
        sys.stdout.flush()
        return False
