"""Per-render consent only. No credentials or provider decisions in preferences."""
from safety import guard,check
import base64, json, os, subprocess
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler

SERVICES={"Gemini":"gemini-3.8-flash-tts","OpenAI":"gpt-4o-mini-tts"}
VOICES={"Gemini":("Kore","Fola","Puck"),"OpenAI":("marin","cedar","alloy")}
STYLES={
 "친절한 안내":"Speak Korean with warm, lively guidance. Vary pitch naturally, stress the control name and pause before the action. Avoid exaggerated excitement.",
 "차분한 설명":"Speak Korean calmly, with clear diction, gentle pitch variation and a measured professional cadence.",
 "경쾌한 소개":"Speak Korean with bright, brisk phrasing, briefly slowing down on the key action."}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def credential(service,env=None):
    if env:return os.getenv(env)
    return (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")) if service=="Gemini" else os.getenv("OPENAI_API_KEY")

def destination(env):
    import re
    if not env or not re.fullmatch(r"PRESENTER_COMPATIBLE_[A-Z0-9_]+_KEY",env):raise ValueError("Dedicated key required")
    host=os.getenv(env[:-3]+"HOST","")
    if len(host)>253 or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}",host):
        raise ValueError("Set a valid HTTPS service hostname")
    return host

def request_audio(service,text,style,voice=None,*,model=None,env=None,host=None):
    # 호환 서비스는 전용 환경변수에 등록한 호스트와 승인 화면에 표시한 호스트가 같아야 한다.
    if service=="Compatible":
        if not model or not voice or not host or host!=destination(env):raise ValueError("Invalid destination")
        service="OpenAI"
    elif host is not None:raise ValueError("Invalid destination")
    if service not in VOICES:raise ValueError("Invalid provider")
    if voice is None:voice=VOICES[service][0]
    if model is None and voice not in VOICES[service]:raise ValueError("Invalid voice")
    guard([text,style])
    if service=="Gemini":
        key=credential(service,env)
        url="https://generativelanguage.googleapis.com/v1beta/interactions"
        headers={"x-goog-api-key":key}
        item=dict(type="text",text=text,annotations=[dict(type="speech_metadata",style=style)])
        body=dict(model=model or SERVICES[service],store=False,input=[dict(type="user_input",content=[item])],
                  response_format=dict(type="audio"),generation_config=dict(speech_config=[dict(voice=voice)]))
    elif service=="OpenAI":
        key=credential(service,env)
        url="https://"+(host or "api.openai.com")+"/v1/audio/speech"
        headers={"Authorization":"Bearer "+(key or "")}
        body=dict(model=model or SERVICES[service],input=text,voice=voice,instructions=style,response_format="wav")
    else:raise ValueError("Unsupported provider")
    if not key:raise ValueError("Missing API key")
    req=Request(url,json.dumps(body).encode(),dict(headers,**{"Content-Type":"application/json"}))
    from urllib.error import HTTPError,URLError
    try:
        with build_opener(NoRedirect()).open(req,timeout=90) as res:
            data=res.read(32000000)
    except HTTPError as exc:
        reason={401:"authentication",403:"access",429:"quota"}.get(exc.code,"provider")
        raise ValueError(reason) from None
    except (URLError,TimeoutError,OSError):
        raise ValueError("network") from None
    if service=="Gemini":
        try:
            clips=[p["data"] for step in json.loads(data)["steps"] if step["type"]=="model_output"
                   for p in step["content"] if p["type"]=="audio"]
        except (KeyError,TypeError,ValueError):
            raise ValueError("Invalid audio response") from None
        if not clips:raise ValueError("No audio")
        data=base64.b64decode(clips[-1],validate=True)
    if data[:4]!=b"RIFF" or data[8:12]!=b"WAVE":raise ValueError("Expected WAV")
    return data

def choose(lines,out):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox,simpledialog
    win=tk.Tk()
    win.title("Presenter · 이번 영상의 내레이션")
    win.attributes("-topmost",True)
    box=ttk.Frame(win,padding=22);box.pack()
    ttk.Label(box,text="어떤 음성을 사용할까요?",font=("Malgun Gothic",15,"bold")).pack(anchor="w")
    ttk.Label(box,text="대사를 확인하세요. 외부 서비스에는 대사와 말투 지시를 전송합니다.\n무료 한도가 확인되지 않으면 파일 가져오기나 자막만 선택하세요.").pack(anchor="w",pady=10)
    preview=tk.Text(box,width=60,height=8,wrap="word")
    preview.insert("1.0","\n".join(f"{i+1}. {t}" for i,t in enumerate(lines)))
    preview.configure(state="disabled");preview.pack()
    choice=ttk.Combobox(box,values=list(STYLES),state="readonly")
    choice.current(1);choice.pack(fill="x",pady=9)
    result=[]
    def accept(service,sample=False):
        nonlocal timer
        win.after_cancel(timer)
        try:
            select(service,sample)
        finally:
            if not result:timer=win.after(90000,win.destroy)
    def select(service,sample):
        folder=None
        if service=="files":
            folder=filedialog.askdirectory(parent=win,title="001.wav, 002.wav 순서로 저장한 폴더 선택")
            if not folder:return
        if service in SERVICES:
            try:guard(lines)
            except ValueError:
                messagebox.showwarning("외부 전송 차단","민감정보 또는 길이를 확인하세요. 로컬 음성이나 자막만 사용할 수 있습니다. "+str(check(lines)[:8]),parent=win)
                return
            import spend
            style=STYLES[choice.get()]
            voice=selectors[service].get()
            if not (os.getenv("OPENAI_API_KEY") if service=="OpenAI" else os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
                messagebox.showwarning("호출 중단","API 키가 설정되지 않았습니다.",parent=win)
                return
            try:
                folder=spend.Batch(out,SERVICES[service],voice,style,lines[:1] if sample else lines)
                summary=("첫 문장 미리듣기 · " if sample else "본편 · ")+f"{service} · {voice} · {folder.count}회 · {folder.chars}자 · 예상 USD {folder.cost/1e6:.6f}"
                if folder.count:
                    limits=simpledialog.askstring("이번 합성의 전송 한도",summary+"\n최대 요청 수, 대사 글자 수, 예상 비용(USD)을 쉼표로 구분하세요.\n0은 외부 호출 차단입니다. 실제 청구액은 달라질 수 있습니다.",initialvalue="0,0,0",parent=win)
                    if not limits:return
                    n,c,m=limits.split(",")
                    folder.approve(int(n),int(c),float(m))
                    if not messagebox.askyesno("외부 전송 최종 확인",summary+"\n검토한 대사와 말투가 외부 서비스로 전송됩니다. 실제 과금 상한은 제공자에서 설정하세요. 진행할까요?",default="no",parent=win):return
                else:folder.approve()
                if sample:
                    import winsound
                    data=folder.render(lambda t:request_audio(service,t,style,voice))[0]
                    winsound.PlaySound(data,winsound.SND_MEMORY)
                    return
            except (OSError,ValueError,OverflowError,RuntimeError):
                messagebox.showwarning("호출 차단","한도와 입력 형식 또는 이전 요청의 미확정 상태를 확인하세요. 자동 재시도하지 않습니다.",parent=win)
                return
        result.append((service,STYLES[choice.get()],folder))
        win.destroy()
    selectors={}
    for name,options in VOICES.items():
        row=ttk.Frame(box)
        row.pack(fill="x",pady=3)
        ttk.Label(row,text=name,width=9).pack(side="left")
        selector=ttk.Combobox(row,values=options,width=9,state="readonly")
        selector.current(0)
        selector.pack(side="left")
        selectors[name]=selector
        ttk.Button(row,text="첫 문장 미리듣기",command=lambda n=name:accept(n,True)).pack(side="left",padx=5)
        ttk.Button(row,text="본편 합성",command=lambda n=name:accept(n)).pack(side="right")
    ttk.Label(box,text="미리듣기도 과금될 수 있습니다. 같은 작업의 동일 음성은 재사용합니다.").pack()
    for name,label in [("files","다른 TTS · 음성 파일 가져오기"),("Windows","Windows 기본 음성 · 로컬")]:
        ttk.Button(box,text=label,command=lambda n=name:accept(n)).pack(fill="x",pady=2)
    ttk.Button(box,text="자막만 만들기",command=win.destroy).pack(fill="x",pady=7)
    win.bind("<Escape>",lambda e:win.destroy())
    timer=win.after(90000,win.destroy)
    win.mainloop()
    return result[0] if result else None

def prepare(out,lines,decision,ffmpeg):
    if not decision:return False
    service,style,folder=decision
    if service=="Windows":return True
    if service in SERVICES:
        from spend import Batch
        guard(lines)
        if not isinstance(folder,Batch) or folder.root!=Path(out).absolute().parent/"voice-cache" or (folder.lines,folder.model,folder.style)!=(tuple(lines),SERVICES[service],style):
            raise ValueError("Missing or altered approval")
        clips=folder.render(lambda line: request_audio(service,line,style,folder.voice))
    elif service!="files":raise ValueError("Invalid service")
    for i,line in enumerate(lines):
        if service=="files":
            data=(Path(folder)/("%03d.wav"%(i+1))).read_bytes()
        else:data=clips[i]
        convert(out,i,data,ffmpeg)
    return True

def convert(out,i,data,ffmpeg):
    subprocess.run([ffmpeg,"-nostdin","-loglevel","error","-n","-f","wav","-i","pipe:0","-ar","22050","-ac","1","-c:a","pcm_s16le",str(out/("line%d.wav"%i))],input=data,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)

if __name__=="__main__":
    import sys,uuid,shutil,story,prefs
    import argparse,providers
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--plan",type=Path)
    group.add_argument("--choose",action="store_true")
    parser.add_argument("--check",action="store_true")
    args=parser.parse_args()
    source=prefs.external(args.source)
    plan=providers.read_file(args.plan) if args.plan else None
    doc=story.read(source/"story.json")
    for f in ("guide.mp4","frames.json"):
        if story.digest(source/f)!=doc["sha256"][f]:raise ValueError("Source changed")
    rows=story.read(source/"frames.json")
    if args.check and args.choose:parser.error("--check requires a fixed plan")
    if args.check:
        lines=[c for c in story.captions(rows,doc["steps"]) if c["voice"]]
        selected=providers.route(lines,plan)
        print(json.dumps([dict(step=c["step"],start=c["start"]/story.FPS,end=c["end"]/story.FPS,
                               profile=name,service=p["service"],model=p.get("model"),voice=p.get("voice"))
                          for c,(name,p) in zip(lines,selected)]))
        raise SystemExit()
    out=prefs.external(source.parent/("voice-"+uuid.uuid4().hex[:12]))
    out.mkdir()
    shutil.copyfile(source/"guide.mp4",out/"guide.mp4")
    doc["steps"][0]["options"]["narration"]=True
    print(out,flush=True)
    story.soundtrack(out,rows,doc["steps"],plan,args.choose)
    if not (out/"narrated.mp4").is_file():raise SystemExit("No narration created")
