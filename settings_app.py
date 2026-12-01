"""Screen OCR settings window (what the desktop shortcut opens).

Turn the background app on/off, change the hotkey, the idle time before the model is unloaded,
and the engine. Every change is saved to config.json at once and applied to the running app.
Closing this window does not stop the background app.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

common.bootstrap_paths()

import ctypes  # noqa: E402
import time  # noqa: E402
import tkinter as tk  # noqa: E402

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
TITLE = "Screen OCR — налаштування"

BG, CARD, FG, MUTED, ACCENT = "#17181c", "#22242a", "#e8e9ec", "#9aa0aa", "#3b82f6"
GREEN, RED, BORDER = "#22c55e", "#ef4444", "#30333b"
FONT = "Segoe UI"


def fmt_seconds(s: int) -> str:
    m, sec = divmod(int(s), 60)
    if m and sec:
        return f"{m} хв {sec} с"
    return f"{m} хв" if m else f"{sec} с"


class SettingsApp:
    def __init__(self):
        self.cfg = common.load_config()
        self.capturing = False
        self._save_job = None

        self.root = tk.Tk()
        self.root.title(TITLE)
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        try:
            self.root.iconbitmap(common.ICON)
        except tk.TclError:
            pass

        wrap = tk.Frame(self.root, bg=BG, padx=22, pady=18)
        wrap.pack(fill="both", expand=True)

        # --- header + status
        head = tk.Frame(wrap, bg=BG)
        head.pack(fill="x")
        tk.Label(head, text="Screen OCR", bg=BG, fg=FG, font=(FONT, 17, "bold")).pack(side="left")
        self.status = tk.Label(head, text="", bg=BG, font=(FONT, 10, "bold"))
        self.status.pack(side="right")
        tk.Label(wrap, text="Виділи текст на екрані — він одразу в буфері обміну.",
                 bg=BG, fg=MUTED, font=(FONT, 10)).pack(anchor="w", pady=(2, 12))

        # --- on/off
        card = self.card(wrap)
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x")
        left = tk.Frame(row, bg=CARD)
        left.pack(side="left", fill="x", expand=True)
        self.run_title = tk.Label(left, text="", bg=CARD, fg=FG, font=(FONT, 11, "bold"), anchor="w")
        self.run_title.pack(fill="x")
        self.model_lbl = tk.Label(left, text="", bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w")
        self.model_lbl.pack(fill="x")
        self.toggle_btn = self.button(row, "", self.toggle)
        self.toggle_btn.pack(side="right")

        # --- hotkey
        card = self.card(wrap)
        tk.Label(card, text="Гаряча клавіша", bg=CARD, fg=FG, font=(FONT, 11, "bold")).pack(anchor="w")
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x", pady=(8, 0))
        self.hk_lbl = tk.Label(row, text="", bg="#2c2f37", fg=FG, font=(FONT, 12, "bold"),
                               padx=14, pady=6, width=18, anchor="w")
        self.hk_lbl.pack(side="left")
        self.hk_btn = self.button(row, "Змінити", self.begin_capture, primary=False)
        self.hk_btn.pack(side="right")
        self.hk_hint = tk.Label(card, text="", bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w", justify="left")
        self.hk_hint.pack(fill="x", pady=(6, 0))

        # --- idle unload
        card = self.card(wrap)
        tk.Label(card, text="Вивантажувати модель після простою", bg=CARD, fg=FG,
                 font=(FONT, 11, "bold")).pack(anchor="w")
        self.idle_lbl = tk.Label(card, text="", bg=CARD, fg=ACCENT, font=(FONT, 13, "bold"))
        self.idle_lbl.pack(anchor="w", pady=(4, 0))
        self.idle = tk.Scale(card, from_=common.IDLE_MIN, to=common.IDLE_MAX, resolution=10,
                             orient="horizontal", showvalue=False, length=390, bg=ACCENT, fg=FG,
                             troughcolor="#2c2f37", highlightthickness=0, bd=0, sliderrelief="flat",
                             sliderlength=22, width=14, activebackground="#60a5fa", command=self.on_idle,
                             cursor="hand2")
        self.idle.set(self.cfg["idle_unload_seconds"])
        self.idle.pack(fill="x", pady=(4, 0))
        marks = tk.Frame(card, bg=CARD)
        marks.pack(fill="x")
        tk.Label(marks, text="10 с", bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="left")
        tk.Label(marks, text="10 хв", bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="right")
        tk.Label(card, text="Менше — швидше звільняє пам'ять. Більше — рідше чекати завантаження (~10 с).",
                 bg=CARD, fg=MUTED, font=(FONT, 9), wraplength=390, justify="left").pack(anchor="w", pady=(6, 0))

        # --- engine
        card = self.card(wrap)
        tk.Label(card, text="Режим розпізнавання", bg=CARD, fg=FG, font=(FONT, 11, "bold")).pack(anchor="w")
        self.engine = tk.StringVar(value=self.cfg["engine"])
        for val, title, sub in [("surya", "Точний", "нейромережа Surya на відеокарті, ~2 с"),
                                ("rapid", "Швидкий", "RapidOCR, ~0.3 с, трохи менш точний")]:
            tk.Radiobutton(card, text=f"{title} — {sub}", value=val, variable=self.engine, command=self.on_engine,
                           bg=CARD, fg=FG, selectcolor="#2c2f37", activebackground=CARD, activeforeground=FG,
                           font=(FONT, 10), anchor="w", bd=0, highlightthickness=0).pack(fill="x", pady=(4, 0))

        tk.Label(wrap, text="Вікно можна закрити — програма продовжить працювати на фоні.",
                 bg=BG, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=(12, 0))

        self.root.update_idletasks()
        try:  # dark title bar (Windows 10 20H1+ / 11)
            hwnd = user32.GetParent(self.root.winfo_id())
            val = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            pass
        self.root.bind("<KeyPress>", self.on_key)
        self.refresh_hotkey()
        self.on_idle(self.cfg["idle_unload_seconds"], save=False)
        self._model_check = 0.0
        self.refresh_status()

    # --- widgets
    def card(self, parent):
        outer = tk.Frame(parent, bg=BORDER, padx=1, pady=1)
        outer.pack(fill="x", pady=(0, 10))
        inner = tk.Frame(outer, bg=CARD, padx=14, pady=12)
        inner.pack(fill="x")
        return inner

    def button(self, parent, text, cmd, primary=True):
        b = tk.Label(parent, text=text, bg=ACCENT if primary else "#2c2f37", fg="white",
                     font=(FONT, 10, "bold"), padx=16, pady=7, cursor="hand2")
        b.bind("<Button-1>", lambda e: cmd())
        return b

    # --- status
    def refresh_status(self):
        running = common.background_running()
        if running:
            self.status.config(text="● Працює на фоні", fg=GREEN)
            self.run_title.config(text="Програма увімкнена")
            self.toggle_btn.config(text="Вимкнути", bg=RED)
        else:
            self.status.config(text="○ Вимкнено", fg=MUTED)
            self.run_title.config(text="Програма вимкнена")
            self.toggle_btn.config(text="Увімкнути", bg=GREEN)
        if time.time() - self._model_check > 3:  # process list check: not too often
            self._model_check = time.time()
            loaded = running and common.engine_loaded()
            self.model_lbl.config(text="Модель: завантажена в пам'ять" if loaded else
                                  "Модель: не завантажена (пам'ять вільна)" if running else
                                  "Гаряча клавіша не працює, поки програма вимкнена")
        self.root.after(1000, self.refresh_status)

    def toggle(self):
        if common.background_running():
            common.signal_background(common.EVENT_QUIT)
        else:
            common.start_background()
        self.toggle_btn.config(text="…")
        self._model_check = 0
        self.root.after(1200, self.refresh_status)

    # --- hotkey capture
    def refresh_hotkey(self):
        self.hk_lbl.config(text=common.pretty_hotkey(self.cfg["hotkey"]), fg=FG)
        self.hk_btn.config(text="Змінити")
        self.hk_hint.config(text="Натисни «Змінити», потім потрібну комбінацію (з Ctrl / Alt / Shift / Win).", fg=MUTED)

    def begin_capture(self):
        if self.capturing:
            self.capturing = False
            self.refresh_hotkey()
            return
        self.capturing = True
        self.hk_lbl.config(text="Натисни комбінацію…", fg=ACCENT)
        self.hk_btn.config(text="Скасувати")
        self.hk_hint.config(text="Esc — скасувати.", fg=MUTED)
        self.root.focus_force()

    def on_key(self, e):
        if not self.capturing:
            return
        vk = e.keycode
        if vk == 0x1B:  # Esc
            self.capturing = False
            self.refresh_hotkey()
            return "break"
        if vk in (0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5):
            return "break"  # modifier alone: wait for the main key

        def down(k):
            return bool(user32.GetAsyncKeyState(k) & 0x8000)
        mods = ((common.MOD_CONTROL if down(0x11) else 0) | (common.MOD_ALT if down(0x12) else 0)
                | (common.MOD_SHIFT if down(0x10) else 0) | (common.MOD_WIN if down(0x5B) or down(0x5C) else 0))
        if not common.key_name(vk):
            self.hk_hint.config(text="Цю клавішу не можна використати — спробуй літеру, цифру або F1–F24.", fg=RED)
            return "break"
        if not mods:
            self.hk_hint.config(text="Потрібен хоча б один модифікатор: Ctrl, Alt, Shift або Win.", fg=RED)
            return "break"
        self.capturing = False
        self.cfg["hotkey"] = common.format_hotkey(mods, vk)
        self.save()
        self.refresh_hotkey()
        self.hk_hint.config(text="✓ Збережено й застосовано.", fg=GREEN)
        return "break"

    # --- idle / engine
    def on_idle(self, value, save=True):
        v = int(float(value))
        self.idle_lbl.config(text=fmt_seconds(v))
        if save and v != self.cfg["idle_unload_seconds"]:
            self.cfg["idle_unload_seconds"] = v
            if self._save_job:
                self.root.after_cancel(self._save_job)
            self._save_job = self.root.after(400, self.save)  # debounce while dragging

    def on_engine(self):
        self.cfg["engine"] = self.engine.get()
        self.save()

    def save(self):
        self._save_job = None
        common.save_config(self.cfg)
        common.signal_background(common.EVENT_RELOAD)  # no-op if the app is not running


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel32.CreateMutexW(None, False, "Local\\ScreenOCR_settings_window")
    if kernel32.GetLastError() == 183:  # window already open: bring it to front
        hwnd = user32.FindWindowW(None, TITLE)
        if hwnd:
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
        return
    if not common.background_running() and "--no-autostart" not in sys.argv:
        common.start_background()  # opening the shortcut = "turn it on"; the button turns it off
    app = SettingsApp()
    app.root.mainloop()
    del mutex


if __name__ == "__main__":
    main()
