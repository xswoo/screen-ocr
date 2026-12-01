import sys, os, glob, time
from PIL import Image
from surya.foundation import FoundationPredictor
from surya.recognition import RecognitionPredictor
from surya.detection import DetectionPredictor
d = os.path.dirname(os.path.abspath(__file__))
fp = FoundationPredictor(); rec = RecognitionPredictor(fp); det = DetectionPredictor()
files = sorted(glob.glob(d + "/[smp]*.png"))
for rnd in range(2):
  for f in files:
    im = Image.open(f).convert("RGB")
    t = time.time(); r = rec([im], det_predictor=det)[0]; dt = time.time() - t
    txt = "\n".join(l.text for l in r.text_lines)
    exp = open(f[:-4] + ".txt", encoding="utf-8").read()
    if rnd: print(f"== {os.path.basename(f)} {dt:.2f}s {'OK' if txt.strip()==exp else 'DIFF'}\n{txt}")
