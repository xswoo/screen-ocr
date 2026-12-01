"""Screen OCR background app: hotkey -> drag a rectangle -> text in the clipboard.

Light process: hotkey, selection overlay, tray icon, clipboard, toasts. It holds no neural network:
the model lives in ocr_worker.py, started on the first capture and closed after
`idle_unload_seconds` of inactivity. Settings come from config.json; the settings window
(settings_app.py) signals named events to make this process reload them or quit.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

common.bootstrap_paths()

import base64  # noqa: E402
import ctypes  # noqa: E402
import ctypes.wintypes as wt  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import queue  # noqa: E402
import struct  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import tkinter as tk  # noqa: E402

from PIL import Image, ImageEnhance, ImageTk  # noqa: E402

HERE = common.HERE
logging.basicConfig(filename=common.LOG, level=logging.INFO, encoding="utf-8",
                    format="%(asctime)s app %(levelname)s %(message)s")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
try:  # physical pixels everywhere, so overlay coords == screenshot coords on scaled displays
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    user32.SetProcessDPIAware()

cfg = common.load_config()
events: "queue.Queue[tuple]" = queue.Queue()


# ---------------------------------------------------------------- hotkey
WM_HOTKEY, WM_QUIT, MOD_NOREPEAT = 0x0312, 0x0012, 0x4000
WH_KEYBOARD_LL, WM_KEYDOWN, WM_SYSKEYDOWN, WM_KEYUP, WM_SYSKEYUP = 13, 0x100, 0x104, 0x101, 0x105
LLKHF_INJECTED = 0x10
VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN = 0x10, 0x11, 0x12, 0x5B, 0x5C


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
kernel32.GetModuleHandleW.restype = wt.HMODULE


class Hotkey:
    """Normal RegisterHotKey first. If the combo is taken (e.g. Win+Shift+T belongs to Windows
    itself), fall back to a low-level keyboard hook that sees the keys first and swallows them —
    the same technique PowerToys uses. The hook only compares a few integers per key press."""

    def __init__(self):
        self.thread_id = 0
        self.thread: threading.Thread | None = None
        self.mode = "off"

    def start(self, spec: str):
        self.stop()
        mods, vk = common.parse_hotkey(spec)
        ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(mods, vk, ready), daemon=True)
        self.thread.start()
        ready.wait(3)
        logging.info("hotkey %s active via %s", spec, self.mode)

    def stop(self):
        if self.thread and self.thread.is_alive():
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
            self.thread.join(2)
        self.thread = None

    def _run(self, mods: int, vk: int, ready: threading.Event):
        self.thread_id = kernel32.GetCurrentThreadId()
        hook = None
        if user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk):
            self.mode = "RegisterHotKey"
        else:
            want = {VK_SHIFT: bool(mods & common.MOD_SHIFT), VK_CONTROL: bool(mods & common.MOD_CONTROL),
                    VK_MENU: bool(mods & common.MOD_ALT)}
            want_win = bool(mods & common.MOD_WIN)
            swallow_up = [False]

            def down(k):
                return bool(user32.GetAsyncKeyState(k) & 0x8000)

            def proc(n_code, w_param, l_param):
                if n_code == 0:
                    kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    if kb.vkCode == vk and not (kb.flags & LLKHF_INJECTED):
                        if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                            if (all(down(k) == w for k, w in want.items())
                                    and (down(VK_LWIN) or down(VK_RWIN)) == want_win):
                                swallow_up[0] = True
                                if want_win:  # stop the Start menu from opening on Win release
                                    user32.keybd_event(0xE8, 0, 0, 0)
                                    user32.keybd_event(0xE8, 0, 2, 0)
                                events.put(("capture",))
                                return 1
                        elif swallow_up[0]:
                            swallow_up[0] = False
                            return 1
                return user32.CallNextHookEx(None, n_code, w_param, l_param)

            self._proc = HOOKPROC(proc)  # keep a reference: ctypes callbacks must not be collected
            hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
            self.mode = "keyboard hook" if hook else "FAILED"
        ready.set()
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:  # sleeps until an event
            if msg.message == WM_HOTKEY:
                events.put(("capture",))
        if hook:
            user32.UnhookWindowsHookEx(hook)
        else:
            user32.UnregisterHotKey(None, 1)


def control_thread():
    """Waits (no CPU) for signals from the settings window."""
    kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
    reload_ev = kernel32.CreateEventW(None, False, False, common.EVENT_RELOAD)
    quit_ev = kernel32.CreateEventW(None, False, False, common.EVENT_QUIT)
    handles = (ctypes.c_void_p * 2)(reload_ev, quit_ev)
    kernel32.WaitForMultipleObjects.argtypes = [wt.DWORD, ctypes.c_void_p, wt.BOOL, wt.DWORD]
    while True:
        r = kernel32.WaitForMultipleObjects(2, handles, False, 0xFFFFFFFF)
        events.put(("reload",) if r == 0 else ("quit",))
        if r != 0:
            return


# ---------------------------------------------------------------- clipboard
def set_clipboard(text: str):
    import win32clipboard as cb
    for _ in range(20):
        try:
            cb.OpenClipboard()
            try:
                cb.EmptyClipboard()
                cb.SetClipboardData(cb.CF_UNICODETEXT, text)
            finally:
                cb.CloseClipboard()
            return
        except Exception:
            time.sleep(0.05)
    raise RuntimeError("clipboard busy")


# ---------------------------------------------------------------- OCR worker process
class Worker:
    """Owns the ocr_worker.py process; jobs are processed one by one in a background thread."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.jobs: "queue.Queue[dict]" = queue.Queue()
        threading.Thread(target=self._loop, daemon=True).start()

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def submit(self, img: Image.Image, anchor, t0: float):
        self.jobs.put({"img": img, "anchor": anchor, "t0": t0})

    def set_idle(self, seconds: int):
        if self.alive():
            self.jobs.put({"set_idle_seconds": seconds})

    def _start(self):
        logging.info("starting OCR worker")
        cmd = [common.worker_exe(), os.path.join(HERE, "ocr_worker.py"), "--engine", cfg["engine"],
               "--idle-seconds", str(cfg["idle_unload_seconds"])]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, cwd=HERE, creationflags=0x08000000)
        if not self.proc.stdout.readline():
            raise RuntimeError("OCR engine failed to start (see screen_ocr.log)")

    def _send(self, payload: dict) -> dict:
        body = json.dumps(payload).encode()
        self.proc.stdin.write(struct.pack("<I", len(body)) + body)
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise BrokenPipeError("worker exited")
        return json.loads(line)

    def _loop(self):
        while True:
            job = self.jobs.get()
            if "set_idle_seconds" in job:
                try:
                    if self.alive():
                        self._send(job)
                except Exception:
                    self.proc = None
                continue
            img, anchor, t0 = job["img"], job["anchor"], job["t0"]
            try:
                buf = io.BytesIO()
                img.save(buf, "PNG")
                payload = {"engine": cfg["engine"], "png": base64.b64encode(buf.getvalue()).decode()}
                for attempt in range(2):  # retry once if the worker had just idled out
                    try:
                        if not self.alive():
                            events.put(("loading", anchor))
                            self._start()
                        reply = self._send(payload)
                        break
                    except (BrokenPipeError, OSError):
                        self.proc = None
                        if attempt:
                            raise
                if not reply.get("ok"):
                    raise RuntimeError(reply.get("error", "OCR error"))
                text = reply["text"]
                logging.info("OCR %.2fs (total %.1fs) %dx%d -> %r", reply["secs"], time.time() - t0,
                             *img.size, text[:120])
                if text:
                    set_clipboard(text)
                events.put(("done", text, anchor, time.time() - t0))
            except Exception as ex:
                logging.exception("OCR job failed")
                events.put(("error", str(ex), anchor))

    def stop(self):
        if self.alive():
            self.proc.kill()


# ---------------------------------------------------------------- UI
WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST, GWL_EXSTYLE = 0x08000000, 0x80, 0x8, -20


def work_area() -> tuple[int, int, int, int]:
    r = wt.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA (primary)
    return r.left, r.top, r.right, r.bottom


class App:
    def __init__(self, worker: Worker, hotkey: Hotkey):
        self.worker, self.hotkey = worker, hotkey
        self.root = tk.Tk()
        self.root.withdraw()
        self.overlay: tk.Toplevel | None = None
        self._toast = None
        self.tray = None
        self.root.after(50, self.poll)

    def poll(self):
        try:
            while True:
                ev = events.get_nowait()
                kind = ev[0]
                if kind == "capture" and self.overlay is None:
                    self.start_capture()
                elif kind == "loading":
                    self.toast("⏳ Завантажую модель…",
                               "Можна працювати далі — текст сам з'явиться в буфері.", ev[1], "#3a6fd8", 4000)
                elif kind == "done":
                    _, text, anchor, secs = ev
                    where = anchor if secs < 3 else None  # user has moved on: show in the corner
                    if text:
                        msg = text if len(text) <= 120 else text[:117] + "…"
                        self.toast("✓ Скопійовано в буфер", msg, where, "#1f7a3a", 2500)
                    else:
                        self.toast("Текст не знайдено", "", where, "#8a5a00", 2000)
                elif kind == "error":
                    self.toast("Помилка OCR", ev[1], None, "#9b1c1c", 5000)
                elif kind == "reload":
                    self.reload()
                elif kind == "quit":
                    self.root.quit()
                    return
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def reload(self):
        global cfg
        new = common.load_config()
        old, cfg = cfg, new
        logging.info("settings reloaded: %s", new)
        if new["hotkey"] != old["hotkey"]:
            self.hotkey.start(new["hotkey"])
            if self.tray is not None:
                self.tray.title = f"Screen OCR — {common.pretty_hotkey(new['hotkey'])}"
        if new["engine"] != old["engine"]:
            self.worker.stop()  # next capture starts the worker with the new engine
        elif new["idle_unload_seconds"] != old["idle_unload_seconds"]:
            self.worker.set_idle(new["idle_unload_seconds"])

    # --- selection overlay
    def start_capture(self):
        import mss
        with mss.MSS() as sct:
            mon = sct.monitors[0]  # whole virtual desktop
            shot = sct.grab(mon)
        self.ox, self.oy = mon["left"], mon["top"]
        self.shot = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        dark = ImageEnhance.Brightness(self.shot).enhance(0.45)

        ov = tk.Toplevel(self.root)
        ov.overrideredirect(True)
        ov.attributes("-topmost", True)
        ov.geometry(f"{mon['width']}x{mon['height']}{mon['left']:+d}{mon['top']:+d}")
        cv = tk.Canvas(ov, width=mon["width"], height=mon["height"], highlightthickness=0,
                       cursor="crosshair", bd=0)
        cv.pack(fill="both", expand=True)
        self.bg_img = ImageTk.PhotoImage(dark)
        cv.create_image(0, 0, image=self.bg_img, anchor="nw")
        self.hint = cv.create_text(user32.GetSystemMetrics(0) // 2 - self.ox, 40,
                                   text="Виділіть область з текстом  •  Esc — скасувати",
                                   fill="white", font=("Segoe UI", 14))
        self.crop_item = cv.create_image(0, 0, anchor="nw")
        self.rect = cv.create_rectangle(0, 0, 0, 0, outline="#4da3ff", width=2)
        self.canvas, self.overlay, self.start, self.crop_img = cv, ov, None, None

        cv.bind("<ButtonPress-1>", lambda e: setattr(self, "start", (e.x, e.y)))
        cv.bind("<B1-Motion>", self.on_drag)
        cv.bind("<ButtonRelease-1>", self.on_release)
        cv.bind("<ButtonPress-3>", lambda e: self.close_overlay())
        ov.bind("<Escape>", lambda e: self.close_overlay())
        ov.after(10, lambda: (ov.lift(), ov.focus_force(),
                              user32.SetForegroundWindow(user32.GetParent(ov.winfo_id()))))

    def _box(self, e):
        x0, y0 = self.start
        return min(x0, e.x), min(y0, e.y), max(x0, e.x), max(y0, e.y)

    def on_drag(self, e):
        if not self.start:
            return
        x0, y0, x1, y1 = self._box(e)
        self.canvas.coords(self.rect, x0, y0, x1, y1)
        if x1 - x0 > 2 and y1 - y0 > 2:
            self.crop_img = ImageTk.PhotoImage(self.shot.crop((x0, y0, x1, y1)))
            self.canvas.itemconfigure(self.crop_item, image=self.crop_img)
            self.canvas.coords(self.crop_item, x0, y0)
        self.canvas.itemconfigure(self.hint, state="hidden")

    def on_release(self, e):
        if not self.start:
            return
        x0, y0, x1, y1 = self._box(e)
        self.close_overlay()
        if x1 - x0 < 5 or y1 - y0 < 5:
            return
        anchor = (x1 + self.ox, y1 + self.oy)
        if self.worker.alive():
            self.toast("⏳ Розпізнаю…", "", anchor, "#3a6fd8", 0)
        self.worker.submit(self.shot.crop((x0, y0, x1, y1)), anchor, time.time())
        self.shot = self.bg_img = self.crop_img = None  # free the screenshot right away

    def close_overlay(self):
        if self.overlay is not None:
            self.overlay.destroy()
        self.overlay = None
        self.start = None

    # --- toast: never takes focus, so typing elsewhere is not interrupted
    def toast(self, title, body, anchor, color, timeout_ms):
        if self._toast is not None and self._toast.winfo_exists():
            self._toast.destroy()
        w = tk.Toplevel(self.root)
        self._toast = w
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.95)
        f = tk.Frame(w, bg="#1e1e1e", highlightbackground=color, highlightthickness=2)
        f.pack()
        tk.Label(f, text=title, bg="#1e1e1e", fg="white", font=("Segoe UI Semibold", 11),
                 anchor="w").pack(fill="x", padx=12, pady=(8, 2 if body else 8))
        if body:
            tk.Label(f, text=body, bg="#1e1e1e", fg="#cfcfcf", font=("Segoe UI", 10),
                     justify="left", wraplength=420, anchor="w").pack(fill="x", padx=12, pady=(0, 8))
        w.update_idletasks()
        hwnd = user32.GetParent(w.winfo_id()) or w.winfo_id()
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                              | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
        l, t, r, b = work_area()
        if anchor is None:  # bottom-right corner, above the taskbar
            x, y = r - w.winfo_reqwidth() - 16, b - w.winfo_reqheight() - 16
        else:
            vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
            vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
            x = min(anchor[0], vx + vw - w.winfo_reqwidth() - 10)
            y = min(anchor[1] + 8, vy + vh - w.winfo_reqheight() - 50)
        w.geometry(f"{x:+d}{y:+d}")
        w.deiconify()
        # Re-assert position/topmost without activating (Tk may reset the position on map).
        user32.SetWindowPos(hwnd, -1, int(x), int(y), 0, 0, 0x0001 | 0x0010 | 0x0040)
        if timeout_ms:
            w.after(timeout_ms, w.destroy)
        w.bind("<Button-1>", lambda e: w.destroy())


# ---------------------------------------------------------------- tray
def start_tray(worker: Worker):
    import pystray

    def open_settings():
        subprocess.Popen([common._exe("ScreenOCR"), os.path.join(HERE, "settings_app.py")], cwd=HERE)

    menu = pystray.Menu(
        pystray.MenuItem("Налаштування", open_settings, default=True),
        pystray.MenuItem("Розпізнати зараз", lambda: events.put(("capture",))),
        pystray.MenuItem(lambda i: "Модель завантажена — вивантажити" if worker.alive()
                         else "Модель не завантажена", lambda: worker.stop(), enabled=lambda i: worker.alive()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Вимкнути Screen OCR", lambda icon: (icon.stop(), events.put(("quit",)))),
    )
    img = Image.open(common.ICON) if os.path.exists(common.ICON) else Image.new("RGB", (64, 64), "blue")
    icon = pystray.Icon("screen_ocr", img, f"Screen OCR — {common.pretty_hotkey(cfg['hotkey'])}", menu)
    icon.run_detached()
    return icon


# ---------------------------------------------------------------- main
def main():
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel32.CreateMutexW(None, False, common.MUTEX_NAME)
    if kernel32.GetLastError() == 183:  # already running
        return

    hotkey = Hotkey()
    hotkey.start(cfg["hotkey"])
    threading.Thread(target=control_thread, daemon=True).start()
    worker = Worker()
    app = App(worker, hotkey)
    icon = start_tray(worker)
    app.tray = icon
    logging.info("started, hotkey %s via %s", cfg["hotkey"], hotkey.mode)
    try:
        app.root.mainloop()
    finally:
        worker.stop()
        hotkey.stop()
        icon.stop()
        logging.info("stopped")
        del mutex


if __name__ == "__main__":
    main()
