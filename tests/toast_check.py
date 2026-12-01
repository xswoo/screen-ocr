"""Shows toasts without touching mouse/keyboard; reports position and whether focus moved."""
import os, sys, ctypes, time
sys.argv = [sys.argv[0], "--hotkey", "ctrl+alt+shift+f11"]
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import screen_ocr as s
u = ctypes.windll.user32
class W:  # dummy worker
    def alive(self): return False
app = s.App(W())
fg0 = u.GetForegroundWindow()
res = []
def show(anchor, label):
    app.toast("✓ Тест", "перевірка позиції", anchor, "#1f7a3a", 0)
    app.root.update()
    hwnd = u.GetParent(app._toast.winfo_id())
    r = ctypes.wintypes.RECT(); u.GetWindowRect(hwnd, ctypes.byref(r))
    res.append((label, anchor, (r.left, r.top), u.GetForegroundWindow() == fg0))
show((800, 500), "near selection")
show(None, "corner")
app._toast.destroy(); app.root.update()
print(res, "workarea", s.work_area())
