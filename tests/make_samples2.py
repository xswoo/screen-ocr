from PIL import Image, ImageDraw, ImageFont
import os
d0=os.path.dirname(os.path.abspath(__file__)); F="C:/Windows/Fonts/"
txt=["Шановні колеги! Нагадуємо, що звіт за листопад","потрібно здати до 05.12.2026 о 18:00.","Отчёт присылайте на report@company.ua","Thanks, HR team — тел. 044 555 12 34"]
f=ImageFont.truetype(F+"segoeui.ttf",15); im=Image.new("RGB",(420,110),"white"); d=ImageDraw.Draw(im)
for i,t in enumerate(txt): d.text((8,6+i*25),t,font=f,fill=(40,40,40))
im.save(d0+"/m0.png"); open(d0+"/m0.txt","w",encoding="utf-8").write("\n".join(txt))
im=Image.new("RGB",(600,90)); d=ImageDraw.Draw(im)
for x in range(600): d.line([(x,0),(x,90)],fill=(int(255*x/600),60,int(255*(1-x/600))))
fb=ImageFont.truetype(F+"impact.ttf",34); d.text((15,8),"ЗНИЖКИ ДО -70%",font=fb,fill="yellow"); d.text((330,8),"SALE",font=fb,fill="white")
d.text((15,55),"Тільки сьогодні! Только сегодня!",font=ImageFont.truetype(F+"georgiai.ttf",20),fill=(255,230,230))
im.save(d0+"/m1.png"); open(d0+"/m1.txt","w",encoding="utf-8").write("ЗНИЖКИ ДО -70% SALE\nТільки сьогодні! Только сегодня!")
