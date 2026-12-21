"""Strictly bounded, non-content preferences. Never accept paths or free text."""
import json, os, math, tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def external(p):
    p=Path(p).absolute()
    if p.resolve().is_relative_to(ROOT): raise ValueError("package is read only")
    for item in [p,*p.parents]:
        if item.is_symlink() or (item.exists() and getattr(item.stat(),"st_file_attributes",0)&1024):
            raise ValueError("redirected path")
    return p

def number(title,value,low,high):
    return dict(type="number",title=title,minimum=low,maximum=high,default=value)

def choice(title,*items):
    return dict(type="string",title=title,enum=list(items),default=items[0])

FIELDS={
 "speed":number("재생 속도 · 배율",1.12,0.5,2),
 "motion":choice("카메라 움직임","smooth","cinematic","steady"),
 "zoom":number("최대 확대 · 배율",1.24,1,1.65),
 "transition":number("전환 시간 · 초",1.15,0.35,2),
 "style":choice("강조 스타일","midnight","ice","mono"),
 "dim":number("주변 어둡기 · %",53,0,85),
 "pointer":choice("클릭 표시","ripple","dot","none"),
 "labels":dict(type="boolean",title="단계별 말풍선",default=False)}
LEGACY=set(FIELDS)
FIELDS.update(typing=choice("다음 시연 · 입력","character","whole"),
              selection=choice("다음 시연 · 선택","explicit","compact"),
              graphic=choice("그래픽","brackets","underline","orbit","plain"))
V13=set(FIELDS)
FIELDS.update(cursorSize=number("커서 크기 · 배율",1,.6,1.8),
              curve=number("커서 곡률",.16,0,.45),
              travel=number("커서 이동 속도",1,.9,2))
V14=set(FIELDS)
FIELDS.update(narration=dict(type="boolean",title="내레이션 사용 (기본 Windows 한국어)",default=True))
DEFAULTS={k:v["default"] for k,v in FIELDS.items()}

def unique(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs): raise ValueError("duplicate")
    return obj

def parse(line):
    return json.loads(line,object_pairs_hook=unique,parse_constant=lambda x: (_ for _ in ()).throw(ValueError()))

def valid(values,partial=False):
    if type(values)!=dict or (not partial and values.keys()!=FIELDS.keys()):raise ValueError("fields")
    for k,v in values.items():
        spec=FIELDS[k]
        if spec["type"]=="number":
            if type(v) not in (float,int) or not math.isfinite(v) or not spec["minimum"]<=v<=spec["maximum"]:
                raise ValueError("range")
        elif spec["type"]=="boolean":
            if type(v)!=bool:raise ValueError("boolean")
        elif v not in spec["enum"]:raise ValueError("choice")
    return values

def path():
    return external(Path(os.environ["LOCALAPPDATA"])/"ComputerUsePresenter"/"preferences.json")

def current():
    p=path()
    if not p.exists():return DEFAULTS.copy()
    data=parse(p.read_text("utf8"))
    if isinstance(data,dict) and set(data) in (LEGACY,V13,V14):data={**DEFAULTS,**data}
    return valid(data)

class Conflict(ValueError):pass

def save(values,expected=None):
    import msvcrt
    p=path()
    p.parent.mkdir(parents=True,exist_ok=True)
    with external(p.with_suffix(".lock")).open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
        if expected is not None and current()!=expected:raise Conflict()
        return replace_preferences(values)

def replace_preferences(values):
    payload=json.dumps(valid(values),sort_keys=True,allow_nan=False)
    p=path()
    p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=p.parent,delete=False) as tmp:
        tmp.write(payload)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name,p)
    if current()!=values:raise ValueError("Concurrent modification")
    return values

def schema(values):
    fields={k:dict(v,default=values[k]) for k,v in FIELDS.items()}
    return dict(type="object",properties=fields,required=list(fields))

PRESETS={
 "guide":dict(DEFAULTS),
 "ojt":dict(DEFAULTS,speed=.75,zoom=1.32,dim=63,transition=1.45),
 "release":dict(DEFAULTS,speed=1.18,zoom=1.16,style="ice",transition=.85,pointer="dot"),
 "intro":dict(DEFAULTS,speed=.93,motion="cinematic",zoom=1.3,transition=1.4,dim=42)}
