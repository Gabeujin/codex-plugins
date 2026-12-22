"""Local, source-frame moderation. No network or global asset paths."""
from pathlib import Path
import bisect, hashlib, re, time
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from prefs import external
import story

def audit(folder):
    data,frames,key=story.source(folder)
    root=external(folder.parent/("audit-"+key))
    root.mkdir(exist_ok=True)
    w,h=data[0]["bounds"][2:]
    for offset in range(0,len(frames),12):
        target=external(root/("%06d.jpg"%offset))
        if target.exists():continue
        page=Image.new("RGB",(1440,1200),"#14243b")
        draw=ImageDraw.Draw(page)
        for j,f in enumerate(frames[offset:offset+12]):
            x,y=j%3*480,j//3*300
            with Image.open(folder/("%06d.png"%f["index"])) as src:
                if src.size!=(w,h):raise ValueError("Unexpected source size")
                src.thumbnail((480,270))
                page.paste(src,(x,y+24))
            draw.text((x+5,y+2),str(f["index"]),fill="white",font=story.font(16))
        with target.open("xb") as file:page.save(file,"JPEG",quality=90)
    print(root,key,len(frames),w,h)
    times=[f["t"] for f in frames]
    for i in range(1,1+sum(r["kind"]=="step" for r in data)):
        observed=story.read(folder/("mark%05d.json"%i))["observed"]
        print("step",i,"result frame",bisect.bisect_right(times,observed)-1)

def replacement(root,item,w,h):
    mode=item.get("mode","blur")
    if mode=="blur":return None
    if mode=="image":
        name=item.get("asset","")
        if not re.fullmatch(r'[\w -]{1,100}\.(?:png|jpg|jpeg)',name,re.I):raise ValueError("Use a local PNG or JPEG filename")
        path=external(root/"branding"/name)
        with Image.open(path,formats=["JPEG","PNG"]) as src:
            if src.width*src.height>20000000:raise ValueError("Asset too large")
            layer=ImageOps.contain(ImageOps.exif_transpose(src).convert("RGBA"),(w,h))
    elif mode=="text":
        text=item.get("text","").strip()
        if not text or len(text)>80 or not text.isprintable():raise ValueError("Invalid banner text")
        for size in range(min(72,h),15,-1):
            face=story.font(size)
            l,t,r,b=face.getbbox(text)
            if r-l<=w-8 and b-t<=h-6:break
        else:raise ValueError("Shorten banner text")
        layer=Image.new("RGBA",(r-l,b-t))
        ImageDraw.Draw(layer).text((-l,-t),text,font=face,fill="white")
    else:raise ValueError("Unknown banner mode")
    bg=Image.new("RGB",(w,h),"#10243b")
    bg.paste(layer,((w-layer.width)//2,(h-layer.height)//2),layer)
    return cv.cvtColor(np.asarray(bg),cv.COLOR_RGB2BGR)

def compile_plan(root,plan,key,count,w,h):
    if set(plan)-{"cues"}!={"source","reviewed","regions"} or plan["source"]!=key or plan["reviewed"] is not True:
        raise ValueError("Review all source frames before export")
    items=plan["regions"]
    if type(items)!=list or len(items)>256:raise ValueError("Invalid regions")
    result=[]
    pixels=0
    for item in items:
        mode=item.get("mode","blur")
        fields={"first","last","rect","mode"}|{"image":{"asset"},"text":{"text"}}.get(mode,set())
        if set(item)-fields:raise ValueError("Unexpected region field")
        a,b=item["first"],item["last"]
        x,y,rw,rh=item["rect"]
        if any(type(n)!=int for n in (a,b,x,y,rw,rh)) or not (0<=a<=b<count and 0<=x<x+rw<=w and 0<=y<y+rh<=h):
            raise ValueError("Invalid moderation bounds")
        if mode!="blur":pixels+=rw*rh
        if pixels>32000000:raise ValueError("Replacement memory limit")
        layer=replacement(root,item,rw,rh)
        if layer is not None:
            digest=hashlib.sha256(layer.tobytes()).hexdigest()
            result.append((a,b,x,y,rw,rh,layer,digest))
        else:result.append((a,b,x,y,rw,rh,None,None))
    return result

def apply(frame,index,regions):
    for a,b,x,y,w,h,layer,_ in regions:
        if not a<=index<=b:continue
        roi=frame[y:y+h,x:x+w]
        if roi.shape[:2]!=(h,w):raise ValueError("Unexpected frame size")
        if layer is None:
            tiny=cv.resize(roi,(min(8,max(1,w//48)),min(5,max(1,h//48))),interpolation=cv.INTER_AREA)
            roi[:]=cv.resize(cv.GaussianBlur(tiny,(5,5),1.8),(w,h),interpolation=cv.INTER_LINEAR)
            if min(w,h)>=48 and cv.Laplacian(roi,cv.CV_32F).var()>12:
                raise ValueError("Review blur coverage")
        else:roi[:]=layer

def register(folder,plan):
    data,frames,key=story.source(folder)
    regions=compile_plan(folder.parent,plan,key,len(frames),*data[0]["bounds"][2:])
    marks=[story.read(folder/("mark%05d.json"%i)) for i in range(1,1+sum(r["kind"]=="step" for r in data))]
    steps=story.scenes(data,marks)
    for step,cue in zip(steps,plan.get("cues",[])):
        if not isinstance(cue,dict) or not isinstance(cue.get("action"),str) or not cue["action"].strip():
            raise ValueError("Missing reviewed action")
        step["text"]=cue["action"]
    story.review_cues(plan,steps,frames,*data[0]["bounds"][2:])
    doc=dict(plan=plan,assets=[r[-1] for r in regions])
    path=external(folder.parent/("moderation-%020d.json"%time.time_ns()))
    story.write(path,doc)
    print(path)

def load(folder,key,data):
    plans=sorted(folder.parent.glob("moderation-*.json"))
    if not plans:raise ValueError("Run audit and moderate before export")
    path=external(plans[-1])
    doc=story.read(path)
    regions=compile_plan(folder.parent,doc["plan"],key,sum(f["kind"]=="frame" for f in data),*data[0]["bounds"][2:])
    if doc["assets"]!=[r[-1] for r in regions]:raise ValueError("Brand asset changed. Review again.")
    return regions,path.name,story.digest(path)

class Choice:
    def __init__(self,root):
        self.root=root
        self.items=[]
        self.pending=None
        self.files=sorted(root.glob("moderation-*.json"))
        if self.files:
            self.plan=story.read(external(self.files[-1]))["plan"]
            self.items=self.plan["regions"]

    def image(self,win):
        from tkinter import filedialog
        import uuid
        src=filedialog.askopenfilename(parent=win,title="사용 권한이 있는 홍보 이미지 선택",filetypes=[("PNG 또는 JPEG","*.png *.jpg *.jpeg")])
        if not src:return
        if src.startswith(("//",chr(92)*2)):raise ValueError("Local files only")
        with Image.open(src,formats=["PNG","JPEG"]) as im:
            if im.width*im.height>20000000:raise ValueError("Asset too large")
            name=uuid.uuid4().hex+".png"
            folder=external(self.root/"branding")
            folder.mkdir(exist_ok=True)
            clean=ImageOps.exif_transpose(im).convert("RGBA")
            clean.info.clear()
            with external(folder/name).open("xb") as stream:clean.save(stream,"PNG")
        return dict(mode="image",asset=name)

    def choose(self,win):
        from tkinter import simpledialog
        n=simpledialog.askinteger("배너 처리","검토한 모든 배너에 적용합니다.\n1  블러     2  홍보 이미지     3  홍보 문구     4  기존 검토안",parent=win,minvalue=1,maxvalue=4)
        if n is None:return
        if n==4:
            self.pending=None
            return "기존 검토안을 유지합니다."
        option=self.option(n,win)
        if not option:return
        for item in self.items:replacement(self.root,option,*item["rect"][2:])
        self.pending=option
        return ("블러","홍보 이미지","홍보 문구")[n-1]+" 처리를 선택했습니다."

    def option(self,n,win):
        from tkinter import simpledialog
        if n==1:return dict(mode="blur")
        if n==2:return self.image(win)
        text=simpledialog.askstring("홍보 문구","광고 또는 자사 홍보임을 표시해 주세요. 최대 80자입니다.",parent=win)
        if text:return dict(mode="text",text=text)

    def commit(self):
        if not self.pending:return
        if self.files!=sorted(self.root.glob("moderation-*.json")):raise ValueError("Review changed")
        regions=[dict(first=i["first"],last=i["last"],rect=i["rect"],**self.pending) for i in self.items]
        register(self.root/"take",dict(self.plan,regions=regions))
