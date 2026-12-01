"""Shared by the background app (screen_ocr.py) and the settings window (settings_app.py)."""
from __future__ import annotations

import ctypes
import json
import logging
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
LOG = os.path.join(HERE, "screen_ocr.log")
ICON = os.path.join(HERE, "assets", "screen_ocr.ico")

MUTEX_NAME = "Local\\ScreenOCR_single_instance"
EVENT_RELOAD = "Local\\ScreenOCR_reload"  # settings window -> background: re-read config.json
EVENT_QUIT = "Local\\ScreenOCR_quit"      # settings window -> background: exit

DEFAULTS = {"engine": "surya", "hotkey": "win+shift+t", "idle_unload_seconds": 600}
IDLE_MIN, IDLE_MAX = 10, 600

kernel32 = ctypes.windll.kernel32
kernel32.OpenMutexW.restype = ctypes.c_void_p
kernel32.CreateEventW.restype = ctypes.c_void_p
kernel32.OpenEventW.restype = ctypes.c_void_p
kernel32.SetEvent.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]


# ---------------------------------------------------------------- config
def load_config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:  # -sig: tolerate a BOM
            data = json.load(f)
        if "idle_unload_minutes" in data and "idle_unload_seconds" not in data:  # old format
            data["idle_unload_seconds"] = float(data["idle_unload_minutes"]) * 60
        cfg.update({k: v for k, v in data.items() if k in DEFAULTS})
    except FileNotFoundError:
        pass
    except Exception:
        logging.exception("bad config.json, using defaults")
    cfg["idle_unload_seconds"] = int(min(IDLE_MAX, max(IDLE_MIN, float(cfg["idle_unload_seconds"]))))
    if parse_hotkey(cfg["hotkey"]) is None:
        cfg["hotkey"] = DEFAULTS["hotkey"]
    return cfg


def save_config(cfg: dict):
    tmp = CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({k: cfg[k] for k in DEFAULTS}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG)


# ---------------------------------------------------------------- hotkeys
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x1, 0x2, 0x4, 0x8
_MOD_NAMES = [("ctrl", MOD_CONTROL), ("alt", MOD_ALT), ("shift", MOD_SHIFT), ("win", MOD_WIN)]


def key_name(vk: int) -> str | None:
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        return chr(vk).lower()
    if 0x70 <= vk <= 0x87:
        return f"f{vk - 0x6F}"
    return {0x20: "space", 0x2C: "printscreen", 0xC0: "`", 0xBD: "-", 0xBB: "=", 0xDB: "[", 0xDD: "]",
            0xBA: ";", 0xDE: "'", 0xBC: ",", 0xBE: ".", 0xBF: "/", 0xDC: "\\"}.get(vk)


def key_vk(name: str) -> int | None:
    for vk in range(0x08, 0xFF):
        if key_name(vk) == name:
            return vk
    return None


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    """'win+shift+t' -> (mods, vk); None if invalid. At least one modifier is required."""
    mods, vk = 0, None
    for part in str(spec).lower().replace(" ", "").split("+"):
        m = dict(_MOD_NAMES).get(part)
        if m:
            mods |= m
        elif part:
            vk = key_vk(part)
    return (mods, vk) if mods and vk else None


def format_hotkey(mods: int, vk: int) -> str:
    return "+".join([n for n, m in _MOD_NAMES if mods & m] + [key_name(vk) or "?"])


def pretty_hotkey(spec: str) -> str:
    names = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win", "printscreen": "PrtSc",
             "space": "Space"}
    return " + ".join(names.get(p, p.upper()) for p in spec.split("+"))


# ---------------------------------------------------------------- background process control
def background_running() -> bool:
    h = kernel32.OpenMutexW(0x00100000, False, MUTEX_NAME)  # SYNCHRONIZE
    if h:
        kernel32.CloseHandle(h)
        return True
    return False


def signal_background(event_name: str) -> bool:
    h = kernel32.OpenEventW(0x0002, False, event_name)  # EVENT_MODIFY_STATE
    if not h:
        return False
    kernel32.SetEvent(h)
    kernel32.CloseHandle(h)
    return True


def _exe(name: str) -> str:
    exe = os.path.join(HERE, "bin", name + ".exe")
    return exe if os.path.exists(exe) else os.path.join(HERE, ".venv", "Scripts", "pythonw.exe")


def start_background():
    subprocess.Popen([_exe("ScreenOCR"), os.path.join(HERE, "screen_ocr.py")], cwd=HERE,
                     creationflags=0x00000008 | 0x00000200,  # DETACHED_PROCESS | NEW_PROCESS_GROUP
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True)


def worker_exe() -> str:
    return _exe("ScreenOCR-Engine")


def engine_loaded() -> bool:
    """Is the model process alive? (cheap: one process snapshot)"""
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq ScreenOCR-Engine.exe", "/NH"],
                         capture_output=True, text=True, creationflags=0x08000000).stdout
    return "ScreenOCR-Engine.exe" in out


def bootstrap_paths():
    """Make the venv importable when running as bin\\ScreenOCR.exe; point Tk at the base Python."""
    import site
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    sp = os.path.join(HERE, ".venv", "Lib", "site-packages")
    if os.path.isdir(sp) and sp not in sys.path:
        site.addsitedir(sp)
    if not os.path.isdir(os.path.join(sys.base_prefix, "tcl")):
        base = None
        try:
            for line in open(os.path.join(HERE, ".venv", "pyvenv.cfg"), encoding="utf-8"):
                if line.startswith("home"):
                    base = line.split("=", 1)[1].strip()
        except OSError:
            pass
        if base:
            os.environ.setdefault("TCL_LIBRARY", os.path.join(base, "tcl", "tcl8.6"))
            os.environ.setdefault("TK_LIBRARY", os.path.join(base, "tcl", "tk8.6"))
    if sys.stdout is None or sys.stderr is None:  # no console: libraries must not write to it
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
