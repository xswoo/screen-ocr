from PIL import Image, ImageDraw, ImageFont
import os
out = os.path.dirname(os.path.abspath(__file__))
F = r"C:\Windows\Fonts"
lines = [
    ("segoeui.ttf", 22, (30,30,30), (255,255,255), "Привіт! Це тестовий текст українською: їжак, ґанок, є, і."),
    ("arial.ttf", 18, (220,60,60), (255,255,255), "Съешь же ещё этих мягких французских булок, да выпей чаю."),
    ("times.ttf", 20, (20,90,200), (245,245,230), "The quick brown fox jumps over the lazy dog 1234567890."),
    ("consola.ttf", 16, (0,200,120), (25,25,30), "Телефон: +380 67 123-45-67, ціна 1 299,50 грн, 15.03.2025"),
    ("segoeuib.ttf", 14, (255,255,255), (40,90,160), "Кнопка «Зберегти зміни» — Settings / Налаштування"),
    ("calibri.ttf", 13, (120,120,120), (255,255,255), "Дрібний сірий текст: email test@mail.com, ID #A7-552."),
]
for i,(font,size,fg,bg,text) in enumerate(lines):
    f = ImageFont.truetype(os.path.join(F,font), size)
    w = int(f.getlength(text))+20; h = size*2
    im = Image.new("RGB",(w,h),bg); ImageDraw.Draw(im).text((10,size//3),text,font=f,fill=fg)
    im.save(os.path.join(out,f"s{i}.png"))
    open(os.path.join(out,f"s{i}.txt"),"w",encoding="utf-8").write(text)
