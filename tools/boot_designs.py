import sys
sys.path.insert(0, 'tools')
from screen_mock import render, COL
from PIL import Image, ImageDraw
BLACK, WHITE, RED, RED_DK, RED_LT, GREEN, GREY, GREY_DK, GREY_LT, YELLOW, YELLOW_DK, YELLOW_LT, BLUE, BLUE_LT, MAG = 257,258,259,260,261,262,268,269,270,271,272,273,265,267,275
SW, SH = 360, 240
def fill(o, x1,y1,x2,y2,c): o.append(("rectf",x1,y1,x2,y2,c))
def text(o,x,y,t,fg,bg=BLACK,sc=1): o.append(("text",x,y,t,fg,bg,sc))
def text_c(o,y,t,fg,bg=BLACK,sc=1): text(o,(SW-len(t)*8*sc)//2,y,t,fg,bg,sc)
def can(o,cx,top,w,h,band,body=GREY_LT,label=None):
    hw=w//2
    fill(o,cx-w//6,top-4,cx+w//6,top,GREY_DK); fill(o,cx-hw+2,top,cx+hw-2,top+4,GREY)
    fill(o,cx-hw,top+4,cx+hw,top+h-4,body); fill(o,cx-hw,top+8,cx+hw,top+8+h//6,band)
    fill(o,cx-hw,top+h-8-h//8,cx+hw,top+h-8,band); fill(o,cx-hw+2,top+h-4,cx+hw-2,top+h,GREY)
    fill(o,cx-hw+3,top+6,cx-hw+5,top+h-6,WHITE)
    if label: text(o,cx-len(label)*4,top+h//2-6,label,BLACK,body,1)
def spaced(t): return " ".join(t.upper())
designs = {}
# A: shelf line-up
o=[]; fill(o,0,0,SW,SH,BLACK)
text_c(o,22,spaced("film camera"),YELLOW_DK)
text_c(o,42,"CANONMOD",WHITE,BLACK,3)
fill(o,SW//2-10,94,SW//2+10,96,YELLOW)
cols=[YELLOW,GREEN,MAG,BLUE,BLACK]
for k,c in enumerate(cols):
    lit = k<3
    can(o,60+k*60,112,38,62,c if lit else GREY_DK, GREY_LT if lit else GREY)
text_c(o,186,"loading film...  3 / 5",GREY_LT)
text_c(o,212,"shoot now, physio later",GREY)
designs["A_shelf_lineup"]=o
# B: film leader
o=[]; fill(o,0,0,SW,SH,BLACK)
can(o,46,70,56,88,YELLOW,label="400")
fill(o,74,84,SW,150,GREY_DK)                         # film strip pulled out of the canister
for x in range(84,SW,22):
    fill(o,x,88,x+10,96,BLACK); fill(o,x,138,x+10,146,BLACK)
fill(o,96,100,SW-8,134,RED_DK)                       # orange-ish film base
text(o,112,104,"CANONMOD",WHITE,RED_DK,2)
text(o,SW-60,112,"> 1",YELLOW,RED_DK,1)
text_c(o,174,"no pain, no grain",GREY_LT)
fill(o,80,206,SW-80,208,GREY_DK); fill(o,80,206,80+(SW-160)*5//8,208,YELLOW)
designs["B_film_leader"]=o
# C: viewfinder minimal
o=[]; fill(o,0,0,SW,SH,BLACK)
for (x,y,dx,dy) in [(20,20,1,1),(SW-20,20,-1,1),(20,SH-20,1,-1),(SW-20,SH-20,-1,-1)]:
    fill(o,min(x,x+24*dx),y-1 if dy>0 else y-1,max(x,x+24*dx),y+1,YELLOW)
    fill(o,x-1,min(y,y+24*dy),x+1,max(y,y+24*dy),YELLOW)
text_c(o,82,"CANONMOD",WHITE,BLACK,3)
fill(o,SW//2-40,134,SW//2+40,136,YELLOW)
text_c(o,148,spaced("frame")+"   0 1",YELLOW_DK)
text_c(o,186,"warm up complete. say cheese",GREY)
fill(o,SW//2-3,112-60,SW//2+3,112-54,RED)            # little REC-style dot
designs["C_viewfinder"]=o
out = sys.argv[1]
ims=[]
for name,ops in designs.items():
    im=render(ops); im.save(f"{out}/{name}.png"); ims.append((name,im))
# D: CHDK logo.dat preview: 150x85, 8 colours, CHDK's red version box underneath
P = {"K":(0,0,0),"W":(255,255,255),"G":(140,140,140),"L":(200,200,200),"r":(130,20,20),"R":(230,40,40),"p":(255,120,120)}
logo = Image.new("RGB",(150,85),(0,0,0)); d=ImageDraw.Draw(logo)
d.rectangle([4,8,34,76],fill=P["L"]); d.rectangle([4,16,34,26],fill=P["R"]); d.rectangle([4,60,34,68],fill=P["R"]); d.rectangle([12,2,26,8],fill=P["G"]); d.rectangle([6,12,8,72],fill=P["W"])
d.rectangle([34,30,150,56],fill=P["r"])
for x in range(38,150,12): d.rectangle([x,32,x+6,35],fill=P["K"]); d.rectangle([x,51,x+6,54],fill=P["K"])
from PIL import ImageFont
f=ImageFont.truetype("/System/Library/Fonts/Menlo.ttc",13)
d.text((44,36),"CANONMOD",fill=P["W"],font=f)
scr = Image.new("RGB",(SW,SH),(30,34,30)); scr.paste(logo,((SW-150)//2,(SH-85)//2-42))
dd=ImageDraw.Draw(scr); bx=(SW-200)//2; by=(SH-40)//2+20+40
dd.rounded_rectangle([bx,by,bx+200,by+44],6,fill=P["R"]); dd.text((bx+40,by+6),"CHDK 1.6.1-6355",fill=P["W"],font=f); dd.text((bx+28,by+24),"Camera: A590 101b",fill=P["W"],font=f)
scr=scr.resize((SW*2,SH*2),Image.NEAREST); scr.save(f"{out}/D_chdk_logo.png"); ims.append(("D_chdk_logo",scr))
w,h=ims[0][1].size
sheet=Image.new("RGB",(2*w+10,2*h+40),"white"); sd=ImageDraw.Draw(sheet)
for k,(name,im) in enumerate(ims):
    x,y=(k%2)*(w+10),(k//2)*(h+20)
    sheet.paste(im,(x,y+18)); sd.text((x+4,y+2),name,fill="black")
sheet.save(f"{out}/boot_options.png")
