"""End-to-end: show a test image on screen, press the hotkey, drag over it, read the clipboard.
Run while screen_ocr.py is running with --hotkey ctrl+alt+shift+f12."""
import ctypes, os, sys, time, threading, tkinter as tk
from PIL import Image, ImageTk
import win32clipboard as cb

ctypes.windll.shcore.SetProcessDpiAwareness(2)
u = ctypes.windll.user32
d = os.path.dirname(os.path.abspath(__file__))
img = Image.open(os.path.join(d, "page.png"))
X, Y = 300, 300

root = tk.Tk(); root.overrideredirect(True); root.attributes("-topmost", True)
root.geometry(f"{img.width}x{img.height}+{X}+{Y}")
ph = ImageTk.PhotoImage(img); tk.Label(root, image=ph, bd=0).pack()

def key(vk, up=False): u.keybd_event(vk, 0, 2 if up else 0, 0)

def drive():
    time.sleep(1.0)
    cb.OpenClipboard(); cb.EmptyClipboard(); cb.CloseClipboard()
    for vk in (0x11, 0x12, 0x10, 0x7B): key(vk)          # ctrl alt shift f12
    for vk in (0x7B, 0x10, 0x12, 0x11): key(vk, True)
    time.sleep(1.0)
    u.SetCursorPos(X + 5, Y + 5); u.mouse_event(2, 0, 0, 0, 0)
    for i in range(1, 21):
        u.SetCursorPos(X + 5 + i * (img.width - 10) // 20, Y + 5 + i * (145 - 5) // 20); time.sleep(0.02)
    u.mouse_event(4, 0, 0, 0, 0)
    for _ in range(240):
        time.sleep(0.25)
        cb.OpenClipboard()
        try:
            t = cb.GetClipboardData(cb.CF_UNICODETEXT) if cb.IsClipboardFormatAvailable(13) else ""
        finally:
            cb.CloseClipboard()
        if t:
            sys.stdout.buffer.write(("CLIPBOARD:\n" + t + "\n").encode("utf-8")); break
    else:
        print("NO CLIPBOARD TEXT")
    root.after(0, root.destroy)

threading.Thread(target=drive, daemon=True).start()
root.mainloop()
