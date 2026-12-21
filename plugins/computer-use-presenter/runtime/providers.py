"""Per-user voice profiles. Scene assignments never go into user preferences."""
import base64,json,re,subprocess
import prefs,voices,spend
from safety import guard

EXAMPLE={"profiles":{
    "slow":{"service":"Windows","rate":-2},
    "guide":{"service":"Gemini","model":voices.SERVICES["Gemini"],"voice":"Kore"},
    "intro":{"service":"OpenAI","model":voices.SERVICES["OpenAI"],"voice":"marin"}}}
LOCAL={"service":"Windows","rate":1}
CALM=voices.STYLES["차분한 설명"]

def config_path():
    return prefs.external(prefs.path().with_name("providers.json"))

def read_file(path):
    path=prefs.external(path)
    if path.stat().st_size>65536:raise ValueError("File too large")
    doc=prefs.parse(path.read_text("utf-8-sig"))
    if type(doc)!=dict:raise ValueError("Object required")
    return doc

def validate(profile):
    if type(profile)!=dict:raise ValueError("Invalid profile")
    if any(not isinstance(v,str) for k,v in profile.items() if k not in ("rate","estimateMicros")):
        raise ValueError("Invalid profile field")
    kind=profile.get("service")
    if kind=="Windows":
        rate=profile.get("rate",1)
        if set(profile)-{"service","voice","rate"} or type(rate)!=int or not -10<=rate<=10:
            raise ValueError("Invalid local options")
        if "voice" in profile and not re.fullmatch(r"[\w .()-]{1,80}",profile["voice"]):
            raise ValueError("Invalid local voice")
        return
    # 설정 파일에서 임의 주소로 인증 키를 보내지 않도록 서비스별 전송 경로를 제한한다.
    if kind not in (*voices.SERVICES,"Compatible") or set(profile)-{"service","model","voice","style","keyEnv","estimateMicros"}:
        raise ValueError("Unsupported provider or option")
    for k in ("model","voice"):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}",profile.get(k,"")):
            raise ValueError("Invalid model or voice")
    if "keyEnv" in profile and not re.fullmatch("PRESENTER_"+kind.upper()+r"_[A-Z0-9_]{1,48}",profile["keyEnv"]):
        raise ValueError("Invalid key variable")
    price=profile.get("estimateMicros",0)
    if type(price)!=int or not 0<=price<=10000000 or (profile["model"]!=voices.SERVICES.get(kind) and not price):
        raise ValueError("Custom models need a per-request estimateMicros")
    if kind=="Compatible":voices.destination(profile.get("keyEnv"))
    guard([profile["model"],profile["voice"],profile.get("style",CALM)])

def profiles():
    p=config_path()
    doc=read_file(p) if p.exists() else {"profiles":{}}
    if set(doc)!={"profiles"} or type(doc["profiles"])!=dict:raise ValueError("Invalid profiles")
    result={"windows":LOCAL,"mute":{"service":"mute"}}
    for name,item in doc["profiles"].items():
        if name in result or not re.fullmatch("[a-z][a-z0-9_-]{0,39}",name):raise ValueError("Profile name")
        validate(item)
        result[name]=item
    return result

def route(lines,plan):
    if plan is None:return [("windows",LOCAL)]*len(lines)
    if type(plan)!=dict or set(plan)-{"default","steps"}:raise ValueError("Invalid plan")
    catalog=profiles()
    steps=plan.get("steps",{})
    default=plan.get("default","windows")
    if not isinstance(default,str) or type(steps)!=dict or set(steps)-{str(c["step"]) for c in lines} or default not in catalog:
        raise ValueError("Unknown step or default")
    ordered=[steps.get(str(c["step"]),default) for c in lines]
    if any(not isinstance(name,str) or name not in catalog for name in ordered):raise ValueError("Unknown profile")
    return [(name,catalog[name]) for name in ordered]

def confirm(summary,details):
    import tkinter as tk
    from tkinter import simpledialog,messagebox
    win=tk.Tk()
    win.title("외부 음성 합성 검토")
    win.attributes("-topmost",True)
    # 전송 대상과 실제 대사를 같은 창에서 확인한 뒤 한 번만 승인한다.
    tk.Label(win,text=summary).pack()
    box=tk.Text(win,width=76,height=18,wrap="word")
    box.insert("1.0",details)
    box.configure(state="disabled")
    box.pack()
    approved=[]
    def accept():
        win.after_cancel(timer)
        limits=simpledialog.askstring("이번 영상 한도",summary+"\n최대 요청 수, 대사 글자 수, 예상 USD를 쉼표로 구분하세요. 실제 청구액은 달라질 수 있습니다.",initialvalue="0,0,0",parent=win)
        if limits and messagebox.askyesno("최종 확인","표시된 외부 서비스로 대사와 말투를 전송할까요? 비용이 발생할 수 있습니다.",default="no",parent=win):
            approved.append(limits)
        win.destroy()
    tk.Button(win,text="한도 설정",command=accept).pack(side="right")
    tk.Button(win,text="취소",command=win.destroy).pack(side="left")
    win.bind("<Escape>",lambda e:win.destroy())
    timer=win.after(180000,win.destroy)
    win.mainloop()
    return approved[0] if approved else None

def authorize(batches,details):
    count=sum(b.count for b in batches)
    chars=sum(b.chars for b in batches)
    cost=sum(b.cost for b in batches)/1e6
    if count:
        if count>100 or chars>8000 or cost>10:raise ValueError("Batch too large")
        limits=confirm(f"전체 {count}회 · {chars}자 · 예상 USD {cost:.6f}",details)
        if not limits:return False
        n,c,m=limits.split(",")
        if not (count<=int(n)<=100 and chars<=int(c)<=8000 and cost<=float(m)<=10):
            raise ValueError("Over budget")
    for b in batches:b.approve(b.count,b.chars,b.cost/1e6)
    return True

def cloud(out,lines,selected):
    groups={}
    for i,(_,p) in enumerate(selected):
        if p["service"] in (*voices.SERVICES,"Compatible"):
            host=voices.destination(p["keyEnv"]) if p["service"]=="Compatible" else None
            key=(p["service"],p["model"],p["voice"],p.get("style",CALM),p.get("keyEnv"),host)
            groups.setdefault(key,[]).append(i)
    if not groups:return {}
    # 모든 장면을 먼저 검사해 뒤쪽 장면에 문제가 있어도 앞부분부터 과금되지 않게 한다.
    guard([c["text"] for c in lines])
    if sum(map(len,groups.values()))>100 or sum(len(lines[i]["text"]) for indices in groups.values() for i in indices)>8000:
        raise ValueError("Combined script too large")
    batches=[]
    details=[]
    for (service,model,voice,style,env,host),indices in groups.items():
        if not voices.credential(service,env):raise ValueError("Missing credential")
        identity=json.dumps([service,model,env,host]) if env or model!=voices.SERVICES[service] else model
        batch=spend.Batch(out,identity,voice,style,[lines[i]["text"] for i in indices])
        floor=max(selected[i][1].get("estimateMicros",0) for i in indices)
        batch.cost=sum(max(floor,spend.quote(t,style)) for t in batch.missing.values())
        batches.append(batch)
        if not batch.count:continue
        details.append(f"{host or service} / {model} / {voice} / {env or '기본 키'}\n{batch.count}회 · 말투 지시 총 {len(style)*batch.count}자 · 예상 USD {batch.cost/1e6:.6f}\n{style}")
        pending=set(batch.missing.values())
        for i in indices:
            text=lines[i]["text"]
            if text in pending:
                details.append(f"{lines[i]['step']} · {text}")
                pending.remove(text)
    if not authorize(batches,"\n".join(details)):return None
    result={}
    for ((service,model,voice,style,env,host),indices),batch in zip(groups.items(),batches):
        clips=batch.render(lambda t:voices.request_audio(service,t,style,voice,model=model,env=env,host=host))
        result.update(zip(indices,clips))
    return result

SCRIPT=r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
foreach($row in ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::ReadLine()))|ConvertFrom-Json)){
    $v=New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        if($row.voice){$v.SelectVoice($row.voice)}
        else {
            $v.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::NotSet,[System.Speech.Synthesis.VoiceAge]::NotSet,0,[cultureinfo]'ko-KR')
            if($v.Voice.Culture.Name -ne 'ko-KR'){throw 'Korean voice unavailable'}
        }
        [IO.File]::WriteAllText((Join-Path $pwd ("speaker"+$row.index+".txt")),$v.Voice.Name)
        $v.Rate=$row.rate
        $v.SetOutputToWaveFile((Join-Path $pwd ("line"+$row.index+".wav")),$f)
        $v.Speak([string]$row.text)
        $v.SetOutputToNull()
    } finally {$v.Dispose()}
}"""

def render(out,lines,plan,ffmpeg):
    selected=route(lines,plan)
    local=[]
    for i,(name,p) in enumerate(selected):
        lines[i].update(profile=name,provider=p["service"],model=p.get("model"),speaker=p.get("voice"),rate=p.get("rate"))
        if p["service"]=="Windows":
            local.append(dict(index=i,text=lines[i]["text"],voice=p.get("voice"),rate=p.get("rate",1)))
    # 로컬 음성을 먼저 만들어 설치되지 않은 목소리 때문에 외부 비용이 발생하는 일을 막는다.
    if local:
        payload=base64.b64encode(json.dumps(local).encode())
        subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",SCRIPT],input=payload+b"\n",
                       cwd=out,check=True,timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
        for row in local:
            i=row["index"]
            lines[i].update(speaker=(out/f"speaker{i}.txt").read_text("utf-8-sig"),rate=row["rate"])
    remote=cloud(out,lines,selected)
    if remote is None:return None
    for i,data in remote.items():voices.convert(out,i,data,ffmpeg)
    names={p["service"] for _,p in selected}
    return next(iter(names)) if len(names)==1 else "mixed"

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["init"]:
        p=config_path()
        p.parent.mkdir(parents=True,exist_ok=True)
        if not p.exists():
            with p.open("x",encoding="utf8") as f:json.dump(EXAMPLE,f,ensure_ascii=False,indent=2)
    elif sys.argv[1:]!=["list"]:raise SystemExit("Use init or list")
    print(json.dumps({k:p["service"] for k,p in profiles().items()}))
