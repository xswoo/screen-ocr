import sys, os, time, glob
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image
import ocr_engine
d = os.path.dirname(os.path.abspath(__file__))
ocr_engine.ENGINE = os.environ.get("OCR_ENGINE", "surya"); ocr_engine.warm_up()
for p in sorted(glob.glob(os.path.join(d, "[smpo]*.png"))):
    t = time.time(); got = ocr_engine.recognize(Image.open(p)); dt = time.time()-t
    exp = open(p[:-4]+".txt", encoding="utf-8").read()
    print(f"[{'OK ' if got==exp else 'DIFF'}] {dt:.2f}s\n  exp: {exp}\n  got: {got}")
