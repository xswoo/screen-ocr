import sys, os, glob
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, ocr_engine as o
from PIL import Image
d = os.path.dirname(os.path.abspath(__file__))
def lev(a, b):
    p = list(range(len(b)+1))
    for i, ca in enumerate(a, 1):
        c = [i]
        for j, cb in enumerate(b, 1): c.append(min(p[j]+1, c[j-1]+1, p[j-1]+(ca != cb)))
        p = c
    return p[-1]
files = sorted(glob.glob(d+"/[smp]*.png"))
o.recognize(Image.new("RGB", (50, 20), "white"))
for sc in [float(x) for x in sys.argv[1:]]:
    def prep(img, sc=sc):
        img = img.convert("RGB"); w, h = img.size
        img = img.resize((round(w*sc), round(h*sc)), Image.LANCZOS)
        return np.pad(np.asarray(img), ((24, 24), (24, 24), (0, 0)), mode="edge")
    o._prepare = prep
    errs = []
    for f in files:
        exp = open(f[:-4]+".txt", encoding="utf-8").read(); got = o.recognize(Image.open(f))
        errs.append(lev(exp, got))
    print(f"x{sc}: total edits {sum(errs)}  per-file {errs}")
