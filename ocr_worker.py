"""OCR worker: a separate process holding the neural network.

Started by screen_ocr.py on the first hotkey press, exits by itself after `idle_minutes` without
requests (freeing all RAM / VRAM), and also exits when the main app goes away (stdin closes).

Protocol over stdin/stdout, one request at a time:
  request : 4-byte little-endian length + UTF-8 JSON {"engine": "surya"|"rapid", "png": <base64>}
  reply   : one JSON line {"ok": true, "text": "...", "secs": 1.23} or {"ok": false, "error": "..."}
"""
import os
import site
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_sp = os.path.join(HERE, ".venv", "Lib", "site-packages")
if os.path.isdir(_sp) and _sp not in sys.path:
    site.addsitedir(_sp)

# Keep the real stdout only for the protocol; libraries must never write into it.
_proto_out = os.fdopen(os.dup(1), "wb", buffering=0)
_proto_in = os.fdopen(os.dup(0), "rb", buffering=0)
_null = os.open(os.devnull, os.O_RDWR)
os.dup2(_null, 1)
os.dup2(_null, 2)
sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")

import base64  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import struct  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

logging.basicConfig(filename=os.path.join(HERE, "screen_ocr.log"), level=logging.INFO, encoding="utf-8",
                    format="%(asctime)s worker %(levelname)s %(message)s")

state = {"last": time.time(), "busy": False,
         "idle": float(sys.argv[sys.argv.index("--idle-seconds") + 1]) if "--idle-seconds" in sys.argv else 600.0}
lock = threading.Lock()


def idle_watchdog():
    while True:
        time.sleep(1)
        with lock:
            if not state["busy"] and time.time() - state["last"] > state["idle"]:
                logging.info("idle for %gs -> exiting, memory released", state["idle"])
                os._exit(0)


def read_exact(n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = _proto_in.read(n - len(buf))
        if not chunk:
            logging.info("main app closed -> exiting")
            os._exit(0)
        buf += chunk
    return buf


def main():
    from PIL import Image
    import ocr_engine

    t = time.time()
    ocr_engine.ENGINE = sys.argv[sys.argv.index("--engine") + 1] if "--engine" in sys.argv else "surya"
    ocr_engine.warm_up()
    logging.info("model loaded: %s in %.1fs", ocr_engine.engine_name(), time.time() - t)
    _proto_out.write(b'{"ready": true}\n')
    threading.Thread(target=idle_watchdog, daemon=True).start()

    while True:
        (n,) = struct.unpack("<I", read_exact(4))
        req = json.loads(read_exact(n).decode("utf-8"))
        if "set_idle_seconds" in req:  # settings changed while the model is loaded
            with lock:
                state["idle"] = float(req["set_idle_seconds"])
            _proto_out.write(b'{"ok": true, "text": "", "secs": 0}\n')
            continue
        with lock:
            state["busy"] = True
        try:
            if req.get("engine") and req["engine"] != ocr_engine.ENGINE:
                ocr_engine.ENGINE = req["engine"]
            img = Image.open(io.BytesIO(base64.b64decode(req["png"])))
            t = time.time()
            text = ocr_engine.recognize(img)
            reply = {"ok": True, "text": text, "secs": round(time.time() - t, 2)}
        except Exception as ex:
            logging.exception("OCR failed")
            reply = {"ok": False, "error": str(ex)}
        finally:
            with lock:
                state["busy"] = False
                state["last"] = time.time()
        _proto_out.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
