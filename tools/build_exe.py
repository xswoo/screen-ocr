"""Builds bin\\ScreenOCR.exe and bin\\ScreenOCR-Engine.exe: copies of the Python launcher with our
own icon and description, so Task Manager shows "Screen OCR" instead of "Python".
The scripts (screen_ocr.py / ocr_worker.py) add the project's .venv to sys.path themselves."""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin")
cfg = open(os.path.join(ROOT, ".venv", "pyvenv.cfg"), encoding="utf-8").read()
BASE = next(l.split("=", 1)[1].strip() for l in cfg.splitlines() if l.startswith("home"))

from PyInstaller.utils.win32 import icon, versioninfo  # noqa: E402

os.makedirs(BIN, exist_ok=True)
for dll in os.listdir(BASE):
    if dll.lower().endswith(".dll"):
        shutil.copy2(os.path.join(BASE, dll), BIN)

ver_tpl = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=(1, 0, 0, 0), prodvers=(1, 0, 0, 0), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
          StringStruct('CompanyName', 'local'),
          StringStruct('FileDescription', '{desc}'),
          StringStruct('FileVersion', '1.0.0'),
          StringStruct('InternalName', '{name}'),
          StringStruct('OriginalFilename', '{name}.exe'),
          StringStruct('ProductName', 'Screen OCR'),
          StringStruct('ProductVersion', '1.0.0')])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"""
pth = "\n".join([os.path.join(BASE, f"python{sys.version_info[0]}{sys.version_info[1]}.zip"),
                 os.path.join(BASE, "DLLs"), os.path.join(BASE, "Lib"), "import site", ""])

for name, desc in [("ScreenOCR", "Screen OCR"), ("ScreenOCR-Engine", "Screen OCR - engine (model)")]:
    exe = os.path.join(BIN, name + ".exe")
    shutil.copy2(os.path.join(BASE, "pythonw.exe"), exe)
    open(os.path.join(BIN, name + "._pth"), "w", encoding="utf-8").write(pth)
    icon.CopyIcons_FromIco(exe, [os.path.join(ROOT, "assets", "screen_ocr.ico")])
    vf = os.path.join(BIN, name + ".ver.txt")
    open(vf, "w", encoding="utf-8").write(ver_tpl.format(desc=desc, name=name))
    versioninfo.write_version_info_to_executable(exe, versioninfo.load_version_info_from_text_file(vf))
    os.remove(vf)
    print("built", exe)
