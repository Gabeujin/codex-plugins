"""Record only a uniquely named Windows client area. No global input listeners."""
import ctypes as c
from ctypes import wintypes as W
from pathlib import Path
import json, subprocess, sys, time
import cv2, numpy as np

u,g=c.windll.user32,c.windll.gdi32
u.SetProcessDpiAwarenessContext.argtypes=[c.c_void_p]
u.SetProcessDpiAwarenessContext(-4)
for fn in [u.GetDC,g.CreateCompatibleDC,g.CreateDIBSection,g.SelectObject]:
    fn.restype=c.c_void_p
g.CreateCompatibleDC.argtypes=[W.HDC]
g.CreateDIBSection.argtypes=[W.HDC,c.c_void_p,W.UINT,c.c_void_p,W.HANDLE,W.DWORD]
g.SelectObject.argtypes=[W.HDC,W.HANDLE]
u.PrintWindow.argtypes=[W.HWND,W.HDC,W.UINT]
enum=c.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
from prefs import external, ROOT
import hashlib, os

def overlay():
    code=ROOT/"runtime"/"Cue.cs"
    name="Cue-"+hashlib.sha256(code.read_bytes()).hexdigest()[:16]+".exe"
    exe=external(Path(os.environ["LOCALAPPDATA"])/"ComputerUsePresenterBin"/name)
    if not exe.exists():
        exe.parent.mkdir(parents=True,exist_ok=True)
        fx=Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319"
        args=[str(fx/"csc.exe"),"/nologo","/target:exe","/optimize+","/platform:x64","/lib:"+str(fx/"WPF"),
              "/reference:System.Xaml.dll,WindowsBase.dll,PresentationCore.dll,PresentationFramework.dll,System.Web.Extensions.dll",
              "/out:"+str(exe),str(code)]
        subprocess.run(args,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    return exe

def windows():
    result=[]
    @enum
    def visit(h,_):
        if u.IsWindowVisible(h):
            result.append(h)
        return True
    u.EnumWindows(visit,0)
    return result

def title(h):
    buf=c.create_unicode_buffer(1024)
    u.GetWindowTextW(h,buf,len(buf))
    return buf.value

def pid(h):
    p=W.DWORD()
    u.GetWindowThreadProcessId(h,c.byref(p))
    return p.value

def bounds(h):
    r,p=W.RECT(),W.POINT()
    if not (u.GetClientRect(h,c.byref(r)) and u.ClientToScreen(h,c.byref(p))):
        raise ValueError("No client")
    return p.x,p.y,r.right,r.bottom

def browser_window(h,name):
    cls=c.create_unicode_buffer(256)
    u.GetClassNameW(h,cls,len(cls))
    return cls.value=="Chrome_WidgetWin_1" and name.endswith((" - Chrome"," - Google Chrome"," - Microsoft Edge"))

class Camera:
    def __init__(self,name):
        self.h,=[h for h in windows() if title(h)==name]
        self.name,self.owner=name,pid(self.h)
        self.browser=browser_window(self.h,name)
        if not u.IsZoomed(self.h):raise RuntimeError("Maximize target before recording")
        self.rect=bounds(self.h)
        x,y,w,h=self.rect
        if w<80 or h<80 or w*h>9000000:
            raise ValueError("Unsupported size")
        info=(c.c_int*10)(40,w,-h,0x200001)
        ptr=c.c_void_p()
        self.dc=g.CreateCompatibleDC(None)
        self.bmp=g.CreateDIBSection(self.dc,info,0,c.byref(ptr),None,0)
        if not ptr.value or not g.SelectObject(self.dc,self.bmp):
            raise OSError("Cannot allocate frame")
        self.data=np.ctypeslib.as_array((c.c_ubyte*(w*h*4)).from_address(ptr.value)).reshape(h,w,4)

    def read(self):
        if (pid(self.h)!=self.owner or (not self.browser and title(self.h)!=self.name) or not u.IsWindowVisible(self.h)
                or not u.IsZoomed(self.h) or u.IsIconic(self.h) or bounds(self.h)!=self.rect):
            raise RuntimeError("Window changed. Start another take.")
        if not u.PrintWindow(self.h,self.dc,3):
            raise OSError("Client capture unavailable")
        return cv2.cvtColor(self.data,cv2.COLOR_BGRA2BGR)

epoch=time.time_ns()-time.monotonic_ns()
def now():
    return (epoch+time.monotonic_ns())//1000000

def record(folder,name,top=0,bottom=0):
    overlay()
    cam=Camera(name)
    top,bottom=int(top),int(bottom)
    if (top or bottom) and not (cam.browser and 0<top<bottom<=cam.rect[3]//3):
        raise ValueError("Check browser notice bounds")
    from dialogs import prompt
    decision,_=prompt(title=name)
    if decision!="yes":
        print("recording_cancelled",decision,flush=True)
        return
    if not u.IsWindowVisible(cam.h) or u.IsIconic(cam.h) or not u.IsZoomed(cam.h) or pid(cam.h)!=cam.owner or title(cam.h)!=name or bounds(cam.h)!=cam.rect:
        raise RuntimeError("Target changed during approval")
    folder.mkdir(parents=True,exist_ok=False)
    print(cam.rect,flush=True)
    start=now()
    with (folder/'timeline.jsonl').open('x',encoding='utf8',buffering=1) as log:
        def event(kind,at=None,**data):
            log.write(json.dumps(dict(t=now() if at is None else at,kind=kind,**data))+'\n')
        event('start',bounds=cam.rect,epoch_ns=epoch,notice=[top,bottom])
        status='failed'
        try:
            loop(cam,folder,event,start)
            status='cancelled' if (folder/'cancel').exists() else ('completed' if (folder/'stop').exists() else 'timeout')
        finally:
            event('end',status=status)

def loop(cam,folder,event,start):
    from concurrent.futures import ThreadPoolExecutor
    from collections import deque
    writes=deque()
    with ThreadPoolExecutor(max_workers=1) as writer, ThreadPoolExecutor(max_workers=1) as closer:
        try:
            capture_loop(cam,folder,event,start,writer,closer,writes)
        finally:
            for future in writes:future.result()

def capture_loop(cam,folder,event,start,writer,closer,writes):
    prev=None
    frames=check=0
    seen=set()
    cue=None
    visible=False
    while now()-start<600000 and not (folder/'stop').exists():
        t=time.perf_counter()
        im=cam.read()
        captured=now()
        if prev is None or not np.array_equal(im,prev):
            if len(writes)>=4:writes.popleft().result()
            writes.append(writer.submit(save_frame,im,folder,frames,None))
            event("frame",at=captured,index=frames)
            prev=im
            frames+=1
        if now()-check>=50:
            cue,visible=update(cam,folder,seen,cue,visible,event,closer)
            check=now()
        time.sleep(max(0,1/30-(time.perf_counter()-t)))
    close_cue(cue)
    if not frames:raise RuntimeError("Empty recording")

def close_cue(cue):
    if cue and cue.poll() is None:
        cue.stdin.close()
        try: cue.wait(timeout=1.5)
        except subprocess.TimeoutExpired: cue.terminate()

def save_frame(im,folder,n,event):
    if n==0 and im.std()<1:
        raise RuntimeError('Empty capture')
    path=folder/('%06d.png'%n)
    if not cv2.imwrite(str(path),im,[cv2.IMWRITE_PNG_COMPRESSION,1]):
        raise OSError('Frame write failed')
    if event:event('frame',index=n)

def update(cam,folder,seen,cue,visible,event,closer):
    for f in sorted(folder.glob('step*.json')):
        if f in seen: continue
        # 다른 창에 강조 표시가 뜨지 않도록 원래 창이 다시 활성화될 때까지 보류
        if u.GetForegroundWindow()!=cam.h:
            if now()-int(f.stem[4:])>12000:
                raise RuntimeError("Recording window is not active")
            break
        seen.add(f)
        if cue:closer.submit(close_cue,cue)
        if visible: event('hidden')
        visible=False
        data=json.loads(f.read_text(encoding='utf-8-sig'))
        event('step',**data)
        cue=show(cam,data)
    active=bool(cue and cue.poll() is None and any(pid(h)==cue.pid for h in windows()))
    if active!=visible:
        event('visible' if active else 'hidden')
    return cue,active

def validate_box(data,w,h):
    x,y=data['x'],data['y']
    width,height=data['width'],data['height']
    if not (0<width<=w and 0<height<=h and width//2<=x<=w-(width+1)//2
            and height//2<=y<=h-(height+1)//2):
        raise ValueError("Focus rectangle outside the recorded client")

def box(folder,left,top,width,height,*labels):
    x,y,w,h=map(int,(left,top,width,height))
    return step(folder,x+w//2,y+h//2,w,h,*labels)

def show(cam,data):
    validate_box(data,*cam.rect[2:])
    x,y,w,h=cam.rect
    if not (0<=data['x']<w and 0<=data['y']<h and u.GetForegroundWindow()==cam.h):
        raise RuntimeError('Verify foreground and client coordinates')
    cmd={key:data[key] for key in ('width','height','text')}
    cmd.update(x=x+data['x'],y=y+data['y'],duration=15000,action='guide')
    proc=subprocess.Popen([str(overlay()),'--controlled'],stdin=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    proc.stdin.write((json.dumps(cmd)+'\n').encode())
    proc.stdin.flush()
    return proc

def step(folder,x,y,w,h,text,context,meaning):
    if min(int(w),int(h))<=0:raise ValueError("Target dimensions")
    if not all(v.strip() for v in (text,context,meaning)) or len(text)>64:
        raise ValueError("Need action, context and meaning")
    stem=folder/('step%d'%now())
    data=dict(x=int(x),y=int(y),width=int(w),height=int(h),text=text,context=context,meaning=meaning)
    with (folder/'timeline.jsonl').open(encoding='utf8') as log:
        first=json.loads(log.readline())
    if first.get('kind')!='start' or (folder/'stop').exists():
        raise RuntimeError("No active recording")
    validate_box(data,*first['bounds'][2:])
    tmp=stem.with_suffix('.tmp')
    tmp.write_text(json.dumps(data),encoding='utf8')
    tmp.rename(stem.with_suffix('.json'))
    for i in range(220):
        time.sleep(.06)
        events=(folder/'timeline.jsonl').read_text(encoding='utf8').splitlines()
        tail=[json.loads(s) for s in events if '"frame"' not in s]
        if tail[-1]['kind']=='visible' and tail[-1]['t']>=int(stem.name[4:]):
            time.sleep(.43)
            print(tail[-1]);return
    raise RuntimeError("No live cue")

def mark(folder,click,typed,result,evidence):
    from story import write
    steps=sorted(folder.glob('step*.json'))
    if not result.strip() or not evidence.strip(): raise ValueError("Describe the observed result")
    origin=json.loads((folder/"timeline.jsonl").open(encoding="utf8").readline())["epoch_ns"]
    note=dict(click=int(click),result=result,evidence=evidence,observation_type="host_reported",observed=(origin+time.monotonic_ns())//1000000)
    if typed!='-':
        times=[int(t) for t in str(typed).split(',')]
        note['input']=times[-1]
        if len(times)>1:note['input_times']=times
    write(folder/('mark%05d.json'%len(steps)),note)
