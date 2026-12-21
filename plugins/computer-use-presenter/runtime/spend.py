"""Job-local immutable reservations. A missing result is never silently retried."""
import hashlib,json,math,os,wave,io
from pathlib import Path
from safety import guard
from prefs import external

def quote(text,style):
    # Estimated microdollars. Budget with a padded 450 microdollars/second.
    return len((text+style).encode())+450*(2+math.ceil(len(text)/4))

def commit(path,data):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())

def audio(data):
    try:
        with wave.open(io.BytesIO(data)) as w:
            if w.getnframes()<1 or len(w.readframes(w.getnframes()))!=w.getnframes()*w.getsampwidth()*w.getnchannels():raise ValueError("Incomplete WAV")
    except (EOFError,wave.Error,OverflowError) as e:raise ValueError("Invalid WAV") from e
    return data

class Batch:
    def __init__(self,out,model,voice,style,lines):
        guard(lines)
        guard([style])
        if len(lines)>100 or sum(map(len,lines))>8000:raise ValueError("Script limit")
        self.model,self.voice,self.style,self.lines=model,voice,style,tuple(lines)
        self.root=external(Path(out).parent/"voice-cache")
        self.root.mkdir(exist_ok=True)
        self.items={}
        self.missing={}
        self.approved=False
        for t in lines:
            digest=hashlib.sha256(json.dumps([model,voice,style,t]).encode()).hexdigest()
            if digest in self.items:continue
            self.items[digest]=t
            wav=external(self.root/(digest+".wav"))
            if wav.exists():audio(wav.read_bytes())
            else:
                if external(self.root/(digest+".pending")).exists():raise ValueError("Uncertain prior charge")
                self.missing[digest]=t
        self.cost=sum(quote(t,style) for t in self.missing.values())
        self.count=len(self.missing)
        self.chars=sum(map(len,self.missing.values()))

    def _snapshot(self):
        return (self.model,self.voice,self.style,self.root,tuple(self.items.items()),tuple(self.missing.items()),self.lines)

    def approve(self,requests=0,chars=0,usd=0):
        if self.approved or not (type(requests)==type(chars)==int and self.count<=requests<=100 and self.chars<=chars<=8000 and type(usd) in (float,int) and math.isfinite(usd) and self.cost/1e6<=usd<=10):
            raise ValueError("Over budget")
        self.approved=self._snapshot()

    def render(self,fetch):
        if self.approved!=self._snapshot():raise ValueError("Not approved")
        self.approved=False
        clips={}
        for digest,t in self.items.items():
            wav=external(self.root/(digest+".wav"))
            if digest in self.missing:
                commit(external(self.root/(digest+".pending")),str(quote(t,self.style)).encode())
                try:
                    data=audio(fetch(t))
                except (ValueError,OSError) as exc:
                    code=str(exc) if str(exc) in ("authentication","access","quota","network") else "unknown"
                    commit(external(self.root/(digest+".failure")),code.encode())
                    raise
                commit(wav,data)
            clips[t]=audio(wav.read_bytes())
        return [clips[t] for t in self.lines]
