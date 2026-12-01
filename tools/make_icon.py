"""Draws assets/screen_ocr.ico: a blue rounded tile with selection corners around a 'T'."""
import os
from PIL import Image, ImageDraw, ImageFont

out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
os.makedirs(out, exist_ok=True)
S = 256
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
# vertical gradient tile
grad = Image.new("RGBA", (S, S))
gd = ImageDraw.Draw(grad)
for y in range(S):
    k = y / S
    gd.line([(0, y), (S, y)], fill=(int(40 + 20 * k), int(120 - 50 * k), int(240 - 40 * k), 255))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((8, 8, S - 8, S - 8), 56, fill=255)
im.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(im)
# selection corners
c, w, m = 52, 14, 40
for (x, y, dx, dy) in [(m, m, 1, 1), (S - m, m, -1, 1), (m, S - m, 1, -1), (S - m, S - m, -1, -1)]:
    d.line([(x, y), (x + dx * c, y)], fill="white", width=w)
    d.line([(x, y), (x, y + dy * c)], fill="white", width=w)
# letter
f = ImageFont.truetype("segoeuib.ttf", 150)
bb = d.textbbox((0, 0), "T", font=f)
d.text(((S - (bb[2] - bb[0])) / 2 - bb[0], (S - (bb[3] - bb[1])) / 2 - bb[1]), "T", font=f, fill="white")
im.save(os.path.join(out, "screen_ocr.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
im.save(os.path.join(out, "screen_ocr.png"))
print("ok")
