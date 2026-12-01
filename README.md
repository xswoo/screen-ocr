# Screen OCR

**Win+Shift+T** → виділи область мишкою → розпізнаний текст сам з'явиться в буфері обміну.
Українська, російська, англійська, цифри, будь-які кольори/фони. Працює локально, без інтернету.

## Запуск
Ярлик **Screen OCR** на робочому столі (тільки вручну, автозапуску немає): відкриває вікно
налаштувань і вмикає фонову частину. Вікно можна закрити — програма лишається в треї.
Вимкнути: кнопка «Вимкнути» у вікні, трей → «Вимкнути Screen OCR», або диспетчер задач → **Screen OCR**.
Esc або права кнопка — скасувати виділення.

> Win+Shift+T — системна комбінація Windows, тому вона перехоплюється низькорівневим хуком клавіатури
> (як у PowerToys). Text Extractor у PowerToys переназначено на недосяжну комбінацію
> (резервна копія: `%LOCALAPPDATA%\Microsoft\PowerToys\TextExtractor\settings.json.bak-screenocr`).

## Як влаштовано
| Процес | Коли живе | Ресурси |
|---|---|---|
| `ScreenOCR.exe` — клавіша, виділення, трей | весь час, поки запущено | ~50 МБ ОЗП, ~0 % CPU, 0 відеопам'яті |
| `ScreenOCR-Engine.exe` — нейромережа | з першого виділення до налаштованого простою (10 с – 10 хв) | ~2.3 ГБ ОЗП, ~1.8 ГБ відеопам'яті |

- Перше виділення після простою: модель вантажиться ~10 с, текст з'являється в буфері сам — можна працювати далі.
- Наступні: ~1.5–2.5 с.
- Після заданого простою без виділень модель закривається й звільняє всю пам'ять.

## Налаштування
У вікні (ярлик або трей → «Налаштування»): гаряча клавіша, час простою (10 с – 10 хв), режим
(точний Surya / швидкий RapidOCR). Застосовується одразу, без перезапуску. Зберігається в `config.json`.

## Встановлення з нуля
Python 3.12, NVIDIA GPU з CUDA (для точного режиму).
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cu128
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python tools\make_icon.py
.venv\Scripts\python tools\build_exe.py
```
Потім ярлик на `bin\ScreenOCR.exe "<шлях>\settings_app.py"` з іконкою `assets\screen_ocr.ico`.
Моделі Surya (~1.5 ГБ) завантажуються автоматично при першому розпізнаванні.

## Файли
- `settings_app.py` — вікно налаштувань; `screen_ocr.py` — фоновий процес; `ocr_worker.py` — процес з моделлю;
  `ocr_engine.py` — движки OCR; `common.py` — спільне (конфіг, клавіші, керування процесом).
- `bin/` — `ScreenOCR.exe` / `ScreenOCR-Engine.exe` (лаунчер Python з власною іконкою й назвою).
  Перезібрати: `pip install pyinstaller`, потім `.venv\Scripts\python tools\build_exe.py`.
- `tests/` — `run_samples.py` (якість), `e2e.py` (наскрізний тест — рухає мишку!).
