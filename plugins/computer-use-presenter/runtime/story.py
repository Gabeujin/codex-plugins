"""Non-destructive, 60 fps guide editing from recorded client frames."""
from pathlib import Path
import motion, transitions
import bisect, hashlib, json, math, os, shutil, subprocess, sys, time
from functools import lru_cache
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FPS=60
def tick(seconds):
    return math.floor(float(seconds)*FPS+.5)

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def write(path,data):
    text=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)
    if "\ufffd" in text: raise ValueError("Invalid text")
    with path.open("x",encoding="utf8",newline="\n") as out: out.write(text)
    if read(path)!=data: raise IOError(path)

def digest(path):
    with path.open("rb") as file: return hashlib.file_digest(file,"sha256").hexdigest()

def ffmpeg():
    local=Path(os.environ["LOCALAPPDATA"])/"hermes/tools"
    tools=[shutil.which("ffmpeg"),*local.glob("ffmpeg-*/bin/ffmpeg.exe")]
    for tool in tools:
        if tool and Path(tool).is_file():return str(tool)
    raise RuntimeError("FFmpeg with libx264 must be on PATH")

def source(folder):
    log=folder/"timeline.jsonl"
    data=[json.loads(line) for line in log.read_text("utf8").splitlines()]
    if data[0]["kind"]!="start" or data[-1]["kind"]!="end": raise ValueError("Unfinished recording")
    if any(a["t"]>b["t"] for a,b in zip(data,data[1:])): raise ValueError("Clock changed")
    frames=[e for e in data if e["kind"]=="frame"]
    if not frames or data[-1].get("status","completed")!="completed":raise ValueError("Missing frames or failed recording")
    hashes=hashlib.sha256(log.read_bytes())
    for i,f in enumerate(frames):
        if f["index"]!=i: raise ValueError("Broken sequence")
        hashes.update(bytes.fromhex(digest(folder/("%06d.png"%i))))
    return data,frames,hashes.hexdigest()

def review_cues(plan,steps,frames,w,h):
    cues=plan.get("cues")
    if type(cues)!=list or len(cues)!=len(steps) or not steps:
        raise ValueError("Review each action and result with audit and moderate")
    times=[f["t"] for f in frames]
    for s,c in zip(steps,cues):
        # 관찰 시점까지 녹화된 마지막 화면과 검토한 문구를 같은 단계에 연결
        i=bisect.bisect_right(times,s["observed"])-1
        if type(c)!=dict or set(c)!={"action","frame","visible","rect","result"} or c["action"]!=s["text"]:
            raise ValueError("Review action for step "+str(s["id"]))
        if type(c["frame"])!=int or i<0 or i!=c["frame"] or times[i]<=s.get("input",s["click"]):
            raise ValueError("Review result frame for step "+str(s["id"]))
        label,text=c["visible"],c["result"]
        if not all(type(v)==str and v.isprintable() and v.strip()==v and 0<len(v)<=160 for v in (label,text)):
            raise ValueError("Missing visible label or explanation")
        if label not in text or text==c["action"]:
            raise ValueError("Describe the visible result for step "+str(s["id"]))
        x,y,rw,rh=c["rect"]
        if not all(type(v)==int for v in (x,y,rw,rh)) or not (0<=x<x+rw<=w and 0<=y<y+rh<=h):
            raise ValueError("Invalid evidence rectangle")
        for region in plan["regions"]:
            a,b,u,v=region["rect"]
            if region["first"]<=i<=region["last"] and intersects((x,y,x+rw,y+rh),(a,b,a+u,b+v)):
                raise ValueError("Masked result for step "+str(s["id"]))
        s.update(result=text,proof=c)

def check_results(report,rows,ss,w,h):
    # 음성 길이에 맞춰 프레임을 추가한 뒤 최종 자막 구간과 검토한 원본을 대조
    report["results"]=[]
    seen=set()
    for i,r in enumerate(rows):
        if "note" in r or r["phase"] not in ("result","outro"):continue
        s=ss[r["step"]-1]
        c=s["proof"]
        if s["id"] not in seen:
            report["results"].append(dict(step=s["id"],start=i,frame=c["frame"]))
            seen.add(s["id"])
        if r["image"]!=c["frame"] or "scroll" in r:
            report["issues"].append([i,"unverified result frame"])
        x,y,rw,rh=c["rect"]
        z,a,b=r["camera"]
        if x*z<a or y*z<b or (x+rw)*z>a+w or (y+rh)*z>b+h:
            report["issues"].append([i,"cropped result"])
    if len(seen)!=len(ss):report["issues"].append([0,"missing result"])

def scenes(data,marks):
    steps=[e for e in data if e["kind"]=="step"]
    if not steps or len(steps)!=len(marks): raise ValueError("Need one observation per cue")
    result=[]
    for i,(s,m) in enumerate(zip(steps,marks)):
        if set(m)-{"input_times","click","input","observed","context","meaning","result","evidence","observation_type"}:
            raise ValueError("Unsupported mark")
        limit=steps[i+1]["t"] if i+1<len(steps) else data[-1]["t"]
        a={**s,**m,"id":i+1,"until":limit}
        for k in ("context","text","meaning","result","evidence"):
            if not isinstance(a.get(k),str) or not a[k].strip(): raise ValueError("Missing "+k)
        if not s["t"]<=a["click"]<=a.get("input",a["click"])<=a["observed"]<=limit:
            raise ValueError("Event outside step "+str(i+1))
        if "input_times" in a:
            stamps=a["input_times"]
            if not stamps or stamps!=sorted(set(stamps)) or stamps[0]<a["click"] or stamps[-1]!=a.get("input"):
                raise ValueError("Invalid input times")
        result.append(a)
    return result

def segment(scene,n,begin,end,phase,event=""):
    for i in range(n):
        yield dict(step=scene["id"],source=round(begin+(end-begin)*i/n),
                   phase=phase,event=event if i==0 else "")

def plan_step(s):
    c=s["click"]
    change=s.get("input",c)
    start=max(s["t"],c-1000)
    yield from segment(s,96,start,c,"guide")
    if change>c:
        yield from segment(s,46,c,change,"focus","click")
    end=s["observed"]
    yield from segment(s,54,change,end,"change","input" if change>c else "click")
    yield from segment(s,78,end,end,"result")

def sample(part,speed):
    spans=[]
    for row in part:
        if not spans or row["phase"]!=spans[-1][-1]["phase"]:spans.append([])
        spans[-1].append(row)
    start=0
    for span in spans:
        length=max(1,round(len(span)/speed))
        if span[0]["phase"]=="typing":length=max(length,len(span))
        if span[0]["phase"]=="focus":
            elapsed=(span[-1]["source"]-span[0]["source"])*len(span)/max(1,len(span)-1)
            length=max(length,round(min(30000,elapsed)*FPS/(1000*speed)))
        for i in range(length):
            pos=i*len(span)/length
            row=dict(span[int(pos)])
            if span[0]["phase"]=="focus":
                row["source"]=round(span[0]["source"]+elapsed*i/length)
            row["event"]=span[0]["event"] if i==0 else ""
            row["local"]=start+pos
            yield row
        start+=len(span)

def point(s,j,w,h):
    opt=s["options"]
    if opt["motion"]=="steady":return (1.,0.,0.)
    limit=opt["zoom"]
    z=min(limit,max(1.045,min(.87*w/s["width"],.78*h/s["height"])))
    entry=ease((j-110)/65) if "input" in s else 0
    z+=entry*(limit-z)
    z=1+(z-1)*(1-ease((j-126)/75))
    cx,cy=s["x"],s["y"]
    if entry:
        cx+=entry*(s.get("anchor",.14)-.5)*s["width"]
    return z,max(0,min(w*(z-1),cx*z-w/2)),max(0,min(h*(z-1),cy*z-h/2))

def flight(rows,ss,w,h):
    route=np.array([point(ss[r["step"]-1],r.get("local",0),w,h) for r in rows])
    for i,r in enumerate(rows):
        if r["phase"] in ("intro","outro"):route[i]=(1,0,0)
    fixed=np.array([ss[r["step"]-1]["options"]["motion"]=="steady" for r in rows])
    distance=np.where(fixed,0,len(rows))
    for i in range(1,len(rows)):distance[i]=min(distance[i],distance[i-1]+1)
    for i in range(len(rows)-2,-1,-1):distance[i]=min(distance[i],distance[i+1]+1)
    smooth=route.copy()
    for i,r in enumerate(rows):
        o=ss[r["step"]-1]["options"]
        pace=ss[r["step"]-1].get("pace",1)
        if r["step"]>1 and "local" in r:
            prev=ss[r["step"]-2].get("pace",1)
            pace=prev+(pace-prev)*(.5+.5*ease(r["local"]/58))
        if "local" in r and r["step"]<len(ss):
            upcoming=ss[r["step"]].get("pace",1)
            pace+=(upcoming-pace)*.5*ease((r["local"]-145)/75)
        radius=max(6,round(30*pace*o["transition"]/o["speed"]*(1.38 if o["motion"]=="cinematic" else 1)))
        if fixed[i]:continue
        left=max(0,i-radius)
        t=(np.arange(left,min(i+radius+1,len(rows)))-i)/radius
        smooth[i]=np.average(route[left:left+len(t)],axis=0,weights=(1-t*t)**2)
        z,x,y=smooth[i]
        scale=ease(distance[i]/radius)
        if z>1:scale=min(scale,(o["zoom"]-1)/(z-1))
        smooth[i]=(1+(z-1)*scale,x*scale,y*scale)
    for i,r in enumerate(rows):
        r["camera"]=smooth[i].tolist()

def path_limit(r,w,h):
    if "cursor" not in r or "note" in r:return 1.
    z,a,b=r["camera"]
    u,v=r["cursor"]
    # 원본에서 가장자리에 가까운 커서는 확대 전보다 여백이 줄지 않도록 제한
    margin=max(98,55*r.get("cursorSize",1)+10)*min(w,h)/1080
    limit=1.
    for p,delta,extent in ((u,u*(z-1)-a,w),(v,v*(z-1)-b,h)):
        if abs(delta)<1e-9:continue
        space=p if delta<0 else extent-p
        limit=min(limit,max(0,space-margin)/abs(delta))
    return limit

def fit_path(rows,w,h,steps=None):
    # 위험 구간 전후 0.4초 동안 확대율과 화면 이동량을 함께 조정
    span=round(.4*FPS)
    ramp=[ease(i/span) for i in range(span)]
    factors=[1.]*len(rows)
    for i,r in enumerate(rows):
        limit=path_limit(r,w,h)
        # 다음 동작으로 카메라가 이동해도 현재 설명의 근거가 잘리지 않도록 양쪽 모서리 보호
        if steps and "note" not in r and r["phase"] in ("result","outro"):
            x,y,rw,rh=steps[r["step"]-1]["proof"]["rect"]
            for corner in ((x,y),(x+rw,y+rh)):
                limit=min(limit,path_limit(dict(camera=r["camera"],cursor=corner),w,h))
        if limit>=1:continue
        for j in range(max(0,i-span+1),min(len(rows),i+span)):
            factors[j]=min(factors[j],limit+(1-limit)*ramp[abs(i-j)])
    for r,t in zip(rows,factors):
        if t<1:
            z,a,b=r["camera"]
            r["camera"]=[1+(z-1)*t,a*t,b*t]

def direction(s):
    if "input" in s:return "typing"
    text=s.get("text","").lower()
    if "신청서" in text and "작성" in text:return "move"
    if any(k in text for k in ("서류함","첨부","등록증",".pdf","신청서","증명서","upload","attach")):return "document"
    if any(k in text for k in ("확정","제출을","삭제","confirm","submit")):return "decision"
    if any(k in text for k in ("선택","체크","목록","참여","select")):return "choice"
    return "move"

def timed(s,ts):
    c=s["click"]
    yield from segment(s,96,max(s["t"],c-1000),c,"guide")
    yield from segment(s,30 if "input" in s else 12,c,c,"press","click")
    end=s.get("input",c)
    last=end
    if "input" in s:
        stamps=s.get("input_times") or [e["t"] for e in s.get("inputs",[]) if c<=e["t"]<=end]
        if stamps:
            for a,b in zip([c]+stamps,stamps+[s["observed"]]):
                i=bisect.bisect_left(ts,a)
                t=ts[i] if i<len(ts) and ts[i]<b else a
                last=max(last,t)
                yield from segment(s,18 if a==c else 32,t,t,"typing")
        else:
            # Keep each captured change while shortening idle gaps.
            changes=ts[bisect.bisect_right(ts,c):bisect.bisect_right(ts,end)]
            for a,b in zip([c]+changes,changes+[end]):
                if b>a:yield from segment(s,min(32,max(1,round((b-a)*.06))),a,b,"typing")
    # 결과를 확인한 시점까지 전환을 재생한 뒤 해당 화면에서 설명 시작
    stop=s["observed"]
    yield from segment(s,96,last,stop,"change","input" if "input" in s else "")
    yield from segment(s,max(110,round((.45+len(s.get("result",""))/8.2)*FPS*s["options"]["speed"])),stop,s["observed"],"result")

def choreograph(rows,ss,w,h):
    def rest(s):
        x,y=s["x"],s["y"]
        return x+min(46,w*.055)*(1 if x<.89*w else -1),y+min(38,h*.055)*(1 if y<.88*h else -1)
    for r in rows:
        s=ss[r["step"]-1]
        j=r.get("local")
        if j is None:continue
        if s["options"]["pointer"]=="none":continue
        prev=ss[r["step"]-2] if r["step"]>1 else None
        x,y=s["x"],s["y"]
        a,b=rest(prev) if prev else (.48*w,.77*h)
        r["cursorSize"]=s["options"].get("cursorSize",1)
        u=ease((j-4)*s["options"].get("travel",1)/74)
        if s["options"]["motion"]=="steady":u=1
        elif j>108:
            tx,ty=rest(s)
            x+=(tx-x)*ease((j-108)/36)
            y+=(ty-y)*ease((j-108)/36)
        dx,dy=x-a,y-b
        bend=4*u*(1-u)*min(s["options"].get("curve",.16),.22*h/max(1,math.hypot(dx,dy)))
        if (a+b+x+y)>(w+h):bend=-bend
        r["cursor"]=[round(min(w-1,max(0,a+dx*u-dy*bend)),3),round(min(h-1,max(0,b+dy*u+dx*bend)),3)]
    for i,r in enumerate(rows):
        if "cursor" in r:
            r["opacity"]=min(ease((i-64)/20),ease((len(rows)-157-i)/24))
            if ss[r["step"]-1]["options"]["motion"]=="steady":
                r["fixed_cursor"]=True
                r["opacity"]*=ease(r["local"]/24)*ease((135-r["local"])/20)

def draw_cursor(im,r,k,q):
    z,a,b=r["camera"]
    x,y=r["cursor"]
    tip=np.array([round((x*z-a)*k),round((y*z-b)*k)])
    j=r["local"]
    scale=q if r.get("fixed_cursor") else q*(1-.14*math.exp(-((j-99)/5)**2))
    scale*=r.get("cursorSize",1)
    poly=np.array([[0,0],[4,45],[15,34],[25,55],[35,50],[25,30],[42,29]])
    pts=np.int32(np.rint(poly*scale))+tip.astype(np.int32)
    left,top=np.maximum(0,tip-12)
    roi=im[top:top+round(80*q*r.get("cursorSize",1))+30,left:left+round(70*q*r.get("cursorSize",1))+30]
    if not roi.size:return
    pts-=np.int32([left,top])
    layer=roi.copy()
    cv.polylines(layer,[pts],True,(9,19,35),max(3,round(9*q)),cv.LINE_AA)
    cv.fillPoly(layer,[pts],(28,24,19),cv.LINE_AA)
    cv.polylines(layer,[pts],True,(255,255,255),max(2,round(4*q)),cv.LINE_AA)
    cv.addWeighted(layer,r["opacity"],roi,1-r["opacity"],0,roi)

def completed(result):
    import re
    return bool(re.fullmatch(r"(?:[^·]{1,16} · )?(?:접수|취소|신청|저장|등록|제출|전송|첨부|처리|조회) 완료(?: · [A-Za-z0-9_-]+)?",result)
                and not re.search("실패|오류|대기|미확인|예정|불가|보류",result))

def accent(im,r,s,q):
    if not s["options"]["labels"] or s["options"].get("graphic")=="plain":return
    h,w=im.shape[:2]
    final="ending" in r
    if final and not completed(r["outcome"]):return
    if final:
        j=r["ending"]
        alpha=ease(j/24)*ease((155-j)/20)
        label=r["outcome"]
    elif s.get("direction") in ("warning","error","decision","approval") and "local" in r:
        j=r["local"]
        alpha=ease(j/22)*ease((120-j)/22)
        label={"warning":"주의 사항","error":"오류 확인","decision":"최종 확인","approval":"승인 확인"}[s["direction"]]
    elif s.get("direction")=="document" and "local" in r:
        j=r["local"]
        alpha=ease(j/24)*ease((122-j)/24)
        label="첨부 서류"
    else:return
    if alpha<=0:return
    if not final and s.get("direction")!="document":
        bg={"error":"#9C2639","approval":"#056353"}.get(s["direction"],"#79410D")
        tag=card(label,bg,"white",round(34*q),int(w*.7),"!")
        place(im,tag,(tag.shape[1]/2+32*q,h*.10 if s["y"]>=.22*h/q else h*.91),alpha)
        return
    u=ease(j/32) if s["options"]["motion"]!="steady" else 1
    side=round(76*q)
    size=round(34*q)
    badge=card(label,"#102338","white",size,int(w*.80)-side,"")
    bh,bw=badge.shape[:2]
    if bh>h*.24:return
    layer=np.zeros((bh,bw+side,4),np.uint8)
    layer[:,side:]=badge
    cv.rectangle(layer,(side//2,2),(side+size,bh-3),(16,35,56,255),-1)
    cv.circle(layer,(side//2+8,bh//2),bh//2-2,(16,35,56,255),-1,cv.LINE_AA)
    col=(80,231,186,255) if final else (106,181,255,255)
    cx,cy=round(side*.71),bh//2
    if final:
        cv.ellipse(layer,(cx,cy),(round(26*q),)*2,0,-90,round(360*u)-90,col,max(2,round(4*q)),cv.LINE_AA)
        path=[(-13,0),(-4,9),(14,-10)]
    else:
        path=[(-17,23),(-17,-23),(6,-23),(18,-11),(18,23),(-17,23)]
        for n in range(2):
            yy=cy+round((n*10-3)*q)
            cv.line(layer,(cx-round(10*q),yy),(cx+round(10*q*u),yy),col,3,cv.LINE_AA)
    points=np.int32([(cx+round(x*q),cy+round(y*q)) for x,y in path])
    if final:
        v=ease((j-12)/25) if s["options"]["motion"]!="steady" else 1
        for n in range(2):
            part=max(0,min(1,2*v-n))
            if part:cv.line(layer,points[n],np.int32(points[n]+part*(points[n+1]-points[n])),col,round(5*q),cv.LINE_AA)
    else:
        cv.polylines(layer,[points],False,col,max(2,round(4*q)),cv.LINE_AA)
    place(im,layer,(w/2 if final else layer.shape[1]/2+32*q,h*.91 if final or s["y"]<h/q*.22 else h*.10),alpha,(1-u)*25*q)

def semantic(s):
    if "input" in s:return "typing"
    text=s.get("text","").lower()
    state=s.get("context","")+" "+s.get("result","")
    for kind,terms in (("error",("오류","실패")),("warning",("경고","주의")),("approval",("승인",))):
        if any(t in s.get("context","")+text for t in terms):return kind
    if any(t in state for t in ("전자 서류함","서류 첨부","서류 선택")) or "첨부" in text:return "document"
    if any(t in text for t in ("확정","제출을","승인","삭제")):return "decision"
    if "조회" in state and "검색" in text:return "move"
    return direction(s)

def intersects(a,b):
    return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]

def layout(rows,ss,w,h):
    k=min(1080/min(w,h),3840/max(w,h))
    W,H=round(w*k/2)*2,round(h*k/2)*2
    k=W/w
    q=min(W,H)/1080
    groups={}
    for r in rows:
        if "note" in r or not 0<=r.get("local",-1)<125:continue
        s=ss[r["step"]-1]
        if not s["options"]["labels"]:continue
        z,a,b=r["camera"]
        x,y=(s["x"]*z-a)*k,(s["y"]*z-b)*k
        dx,dy=s["width"]*k*z/2+42*q,s["height"]*k*z/2+42*q
        blocks=[(x-dx,y-dy,x+dx,y+dy)]
        if semantic(s) in ("document","decision","error","warning","approval"):
            blocks.append((0,0,360*q,180*q) if s["y"]>=h*.22 else (0,H-180*q,360*q,H))
        if "cursor" in r:
            u,v=r["cursor"]
            u,v=(u*z-a)*k,(v*z-b)*k
            size=q*s["options"].get("cursorSize",1)
            blocks.append((u-15,v-15,u+52*size+12,v+65*size+12))
        groups.setdefault(r["step"],[]).append((r,blocks,x,y))
    for i,items in groups.items():
        s=ss[i-1]
        x,y=items[-1][2:]
        for fs in (44,38,32,26):
            size=round(fs*q)
            th,tw=card(s["text"],"#1C2434","white",size,int(W*.91),str(i)).shape[:2]
            if tw>W-16 or th>H-16:continue
            def rect(u,v):
                l=round(min(W-tw-8,max(8,u-tw/2)))
                t=round(min(H-th-8,max(8,v-th/2)))
                return l,t,l+tw,t+th
            places=[rect(x,y+sign*(th/2+items[-1][1][0][3]-y+48*q)) for sign in (1,-1)]
            places.extend(rect(cx,cy) for cy in (H*.78,H*.22,H*.5,H*.92,H*.08) for cx in (x,W*.5,W*.2,W*.8))
            def clear(p,blocks):return not any(intersects(p,b) for b in blocks)
            best=min(places,key=lambda p:sum(not clear(p,b) for _,b,_,_ in items))
            if all(clear(best,b) for _,b,_,_ in items) or fs==26:
                for r,b,_,_ in items:
                    p=best if clear(best,b) else next((p for p in places if clear(p,b)),None)
                    if p is None:raise ValueError("Shorten caption or reduce zoom")
                    r.update(tip=list(p),tipSize=size)
                break
        else:raise ValueError("Caption does not fit")

def base_plan(ss,frames,data):
    if frames[0]["t"]>ss[0]["click"]:
        raise ValueError("Missing pre-click frame. Include the last frame before the cut.")
    first=max(frames[0]["t"],ss[0]["click"]-1000,ss[0]["t"])
    rows=list(segment(ss[0],64,first,first,"intro"))
    times=[f["t"] for f in frames]
    for s in ss:
        s["direction"]=semantic(s)
        s["pace"]={"typing":1.23,"document":1.08,"choice":.86,"error":1.25,"warning":1.2,"approval":1.32,"decision":1.32,"move":1.0}[s["direction"]]
        rows.extend(sample(list(timed(s,times)),s["options"]["speed"]))
    rows.extend(segment(ss[-1],156,rows[-1]["source"],ss[-1]["observed"],"outro"))
    result=ss[-1].get("result","").strip()
    if result:
        for j,r in enumerate(rows[-156:]):
            r.update(ending=j,outcome=result if len(result)<=38 else "마지막 단계")
    flight(rows,ss,*data[0]["bounds"][2:])
    choreograph(rows,ss,*data[0]["bounds"][2:])
    for i,r in enumerate(rows):
        r.update(base=i,image=max(0,bisect.bisect_right(times,r["source"])-1))
    return rows

def animate(rows,change,w,h):
    i=tick(change["at"])
    count=tick(change["seconds"])
    if not 0<=i or count<6 or i+count>len(rows):raise ValueError("Camera interval")
    x,y,z=change["x"],change["y"],change["zoom"]
    if not (0<=x<=1 and 0<=y<=1 and 1<=z<=2):raise ValueError("Camera range")
    target=(z,w*min(z-1,max(0,x*z-.5)),h*min(z-1,max(0,y*z-.5)))
    for j,r in enumerate(rows[i:i+count]):
        if "note" in r or "directed" in r:raise ValueError("Overlapping shot")
        t=ease(min(j,count-1-j)/(.35*(count-1)))
        r["camera"]=[a+(b-a)*t for a,b in zip(r["camera"],target)]
        r["directed"]=True

def timeline(rows,edits,w,h):
    if not isinstance(edits,list) or len(edits)>100:raise ValueError("Edit limit")
    holds=[]
    for e in edits:
        kind=e.get("kind","hold")
        if kind=="camera":animate(rows,e,w,h)
        elif kind=="graphic":
            from prefs import FIELDS
            i,count=tick(e["at"]),tick(e["seconds"])
            if i<0 or count<6 or i+count>len(rows) or e["effect"] not in FIELDS["graphic"]["enum"]:
                raise ValueError("Invalid graphic interval or style")
            for j,row in enumerate(rows[i:i+count]):
                if "note" in row:raise ValueError("Choose an interval outside the pause")
                row["graphic"]=dict(effect=e["effect"],elapsed=j,count=count)
        elif kind=="hold":holds.append(e)
        else:raise ValueError("Edit type")
    if sum(tick(e["seconds"]) for e in holds)>FPS*600:raise ValueError("Hold duration limit")
    return list(insert(rows,holds))

def insert(rows,edits):
    slots={}
    for edit in edits:
        i=tick(edit["at"])
        count=tick(edit["seconds"])
        if float(edit["at"])<0 or not 0<=i<len(rows) or not 1<=count<=FPS*120: raise ValueError("Invalid time range")
        if len(edit["text"])>350 or not edit["text"].strip(): raise ValueError("Missing text")
        slots.setdefault(i,[]).append((edit,count))
    for i,row in enumerate(rows):
        for edit,count in slots.get(i,[]):
            for j in range(count):
                yield dict(row,parent=i,event="",phase="pause",note=edit,elapsed=j,hold=count)
        yield dict(row,parent=i)

def group(rows,ss,start):
    cuts=[]
    for i,r in enumerate(rows):
        key=(r["step"],r["phase"],r.get("note"))
        if i==0 or key!=old or r.get("elapsed")==0:
            s=ss[r["step"]-1]
            cuts.append(dict(first=i,step=s["id"],phase=r["phase"],context=s["context"],
                    action=s["text"],meaning=s["meaning"],result=s["result"],note=r.get("note"),
                    from_ms=r["source"]-start))
        cuts[-1].update(end=i+1,to_ms=r["source"]-start)
        old=key
    return cuts

def ease(t):
    t=max(0,min(1,t))
    return t*t*t*(10+t*(-15+6*t))

@lru_cache(64)
def font(size):
    return ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf",size)

def lines(text,face,width):
    result=[]
    for line in text.split("\n"):
        row=""
        for word in line.split():
            if row and face.getlength(row+" "+word)>width:
                result.append(row)
                row=""
            for ch in (" " if row else "")+word:
                if face.getlength(row+ch)>width:
                    result.append(row)
                    row=""
                row+=ch
        result.append(row)
    return result

@lru_cache(32)
def card(text,bg,fg,size,limit,badge):
    f=font(size)
    pad=round(size*.82)
    offset=round(size*1.85) if badge else 0
    body=lines(text,f,limit-offset-pad*2)
    width=math.ceil(max(f.getlength(z) for z in body))+2*pad+offset
    line=round(size*1.44)
    height=round(size*1.38)+len(body)*line
    im=Image.new("RGBA",(width+4,height+4))
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((2,2,width+1,height+1),int(size*.76),bg,outline="#556580" if badge else bg,width=2)
    if badge:
        x,y=pad+size*.65,height/2
        d.ellipse((x-size*.68,y-size*.68,x+size*.68,y+size*.68),"#367FFF" if bg!="#111111" else "#555555")
        d.text((x,y),badge,font=font(int(size*.74)),anchor="mm",fill="white")
    for i,z in enumerate(body):
        d.text((pad+offset,height/2+(i-(len(body)-1)/2)*line),z,font=f,anchor="lm",fill=fg)
    return np.array(im)

def paste(im,layer,x,y,alpha):
    h,w=layer.shape[:2]
    dst=im[y:y+h,x:x+w]
    if dst.shape[:2]!=(h,w): raise ValueError("Overlay exceeds frame")
    mask=layer[:,:,3:4].astype(np.float32)*(alpha/255)
    dst[:]=dst*(1-mask)+layer[:,:,2::-1]*mask

def place(im,layer,center,alpha,dy=0):
    h,w=im.shape[:2]
    lh,lw=layer.shape[:2]
    x=round(min(w-lw-6,max(6,center[0]-lw/2)))
    y=round(min(h-lh-6,max(6,center[1]-lh/2+dy)))
    paste(im,layer,x,y,alpha)

def rounded(im,rect,r,col,thick):
    l,t,b,d=rect
    for x,y,a in ((l+r,t+r,180),(b-r,t+r,270),(b-r,d-r,0),(l+r,d-r,90)):
        cv.ellipse(im,(x,y),(r,r),0,a,a+90,col,thick,cv.LINE_AA)
    for x in (l,b):cv.line(im,(x,t+r),(x,d-r),col,thick,cv.LINE_AA)
    for y in (t,d):cv.line(im,(l+r,y),(b-r,y),col,thick,cv.LINE_AA)

def spotlight(im,rect,amount,q,options,color):
    l,t,r,b=rect
    dim=cv.convertScaleAbs(im,alpha=1-options["dim"]*.01*amount)
    dim[t:b,l:r]=im[t:b,l:r]
    radius=min(int(37*q),(r-l)//2,(b-t)//2)
    decorated=dim.copy()
    rounded(decorated,rect,radius,color,max(2,round(6*q)))
    cv.addWeighted(decorated,amount,dim,1-amount,0,im)

def tap(im,x,y,t,q,mode):
    if mode=="none" or not 0<=t<1:return
    copy=im.copy()
    r=round(q*(21+72*(1-(1-t)**3)))
    if mode=="ripple":cv.circle(copy,(x,y),r,(255,255,255),max(2,int(5*q)),cv.LINE_AA)
    cv.circle(copy,(x,y),int(q*(18+9*math.sin(t*math.pi))),(255,255,255),-1,cv.LINE_AA)
    cv.addWeighted(copy,.93*(1-ease(t)),im,1-.93*(1-ease(t)),0,im)

def guide(im,r,s,x,y,k,q):
    j=r["local"]
    if s["options"]["motion"]=="steady":j=70 if j<125 else 135
    alpha=ease(j/36)*ease((134-j)/36)
    dx=round(k*s["width"]/2+q*(16+15*(1-ease(j/31))))
    dy=round(k*s["height"]/2+q*(16+15*(1-ease(j/31))))
    h,w=im.shape[:2]
    rect=max(6,x-dx),max(6,y-dy),min(w-6,x+dx),min(h-6,y+dy)
    o=s["options"]
    color,bg,fg={"midnight":((255,158,77),"#1C2434","white"),"ice":((243,235,104),"#DBFAFF","#06273C"),"mono":((255,255,255),"#111111","white")}[o["style"]]
    spotlight(im,rect,alpha,q,o,color)
    if "graphic" not in r and o["motion"]!="steady":
        motion.draw(im,rect,o.get("graphic","plain"),ease(j/40),alpha,q,color)
    if o["motion"]!="steady":tap(im,x,y,(j-96)/34,q,o["pointer"])
    if not o["labels"]:return
    if "tip" in r:
        l,t,_,_=r["tip"]
        tip=card(s["text"],bg,fg,r["tipSize"],int(w*.91),str(s["id"]))
        paste(im,tip,l,t,ease((j-6)/26)*ease((124-j)/24))
        return
    tip=card(s["text"],bg,fg,round(44*q),int(w*.91),str(s["id"]))
    sign=1 if y<h*.64 else -1
    cy=y+sign*(dy+tip.shape[0]/2+64*q)
    place(im,tip,(x,cy),ease((j-6)/26)*ease((124-j)/24),sign*32*q*(1-ease(j/32)))

def notice(im,r,q):
    note=r["note"]
    amt=ease((r["elapsed"]+1)/min(15,r["hold"]*.25))*ease((r["hold"]-r["elapsed"])/min(13,r["hold"]*.25))
    h,w=im.shape[:2]
    layer=card(note["text"],note.get("bg","#CA2539"),note.get("fg","#FFFFFF"),round(q*49),int(w*.9),"")
    y={"top":.2,"center":.5,"bottom":.8}[note.get("position","center")]
    im[:]=cv.convertScaleAbs(im,alpha=1-.57*amt)
    place(im,layer,(w/2,h*y),amt,28*q*(1-amt))

def falloff(im,y,q,amount):
    if not amount:return
    offset=np.abs(np.arange(len(im))-y)
    lum=1-amount*np.clip((offset/q-225)/420,0,1)**1.3*.94
    np.multiply(im,lum[:,None,None].astype(np.float32),out=im,casting="unsafe")

def compose(raw,r,s,W,H):
    h,w=raw.shape[:2]
    z,a,b=r["camera"]
    k=W/w
    q=min(W,H)/1080
    mat=np.array([[k*z,0,-a*k],[0,k*z,-b*k]])
    im=cv.warpAffine(raw,mat,(W,H),flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
    x,y=round((s["x"]*z-a)*k),round((s["y"]*z-b)*k)
    if "note" in r:
        notice(im,r,q)
        return im
    if 0<=r.get("local",-1)<135 and 12<x<W-12 and 12<y<H-12:guide(im,r,s,x,y,k*z,q)
    if "input" in s and r.get("local",-1)>114 and not r.get("directed"):
        j=r["local"]
        fade=ease((j-114)/38)*ease((196-j)/42)
        falloff(im,y,q,fade*ease((z-1.065)/.21)*s["options"]["dim"]/100)
    if "graphic" in r:
        g=r["graphic"]
        n=g["elapsed"]
        span=min(24,g["count"]*.36)
        a=ease(n/span)*ease((g["count"]-1-n)/span)
        dx=round(k*z*s["width"]/2+12*q)
        dy=round(k*z*s["height"]/2+12*q)
        motion.draw(im,(x-dx,y-dy,x+dx,y+dy),g["effect"],ease(n/span),a,q,(255,158,77))
    accent(im,r,s,q)
    if "cursor" in r:draw_cursor(im,r,k,q)
    return im

def encode(dest,folder,rows,ss,w,h,regions):
    k=min(1080/min(w,h),3840/max(w,h))
    W,H=round(w*k/2)*2,round(h*k/2)*2
    cmd=[ffmpeg(),"-loglevel","error","-n","-f","rawvideo","-vcodec","rawvideo","-pix_fmt","bgr24",
        "-s",f"{W}x{H}","-r",str(FPS),"-i","-","-an","-c:v","libx264","-threads","4","-preset","veryfast","-crf","15",
        "-pix_fmt","yuv420p","-movflags","+faststart",str(dest)]
    cv.setNumThreads(4)
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as p:
        stream(p.stdin,folder,rows,ss,W,H,regions)
        p.stdin.close()
        if p.wait():raise RuntimeError("Encoding failed")
    return W,H

def stream(pipe,folder,rows,ss,W,H,regions):
    import moderation
    @lru_cache(4)
    def load(index):
        raw=cv.imread(str(folder/("%06d.png"%index)))
        moderation.apply(raw,index,regions)
        return raw
    cached=None
    # 자막이 바뀌는 시점에만 글자와 배경을 다시 그려 같은 장면의 렌더링 비용 절감
    subs={c["start"]:c for c in captions(rows,ss)}
    for i,r in enumerate(rows):
        if i in subs:
            cue=subs[i]
            layer=card(cue["text"],"#0C2038","white",round(min(W,H)*.039),int(W*.91),"")
            if layer.shape[0]>H*.23:raise ValueError("Split long caption")
            cached=None
        if i==cue["end"]:cached=None
        last=r["image"]
        raw=load(last)
        if "scroll" in r:
            raw=transitions.translate(raw,load(r["scroll"][1]),r["scroll"])
        still=(r.get("local",-1)>=196 and not any(key in r for key in ("graphic","note","ending")))
        key=(last,r["step"],*r["camera"],r.get("cursor"),r.get("opacity")) if still and "scroll" not in r else None
        if key is None or key!=cached:
            s=ss[r["step"]-1]
            image=compose(raw,r,s,W,H)
            # 카메라 확대와 이동을 반영한 뒤 녹화 알림줄만 제거
            start,stop=s.get("notice",[0,0])
            if stop and "note" not in r:
                z,_,offset=r["camera"]
                a,b=[max(0,min(H,round((v*z-offset)*W/raw.shape[1]))) for v in (start,stop)]
                if b>a:
                    image[a:H-b+a]=image[b:].copy()
                    image[H-b+a:]=(56,32,12)
            if i<cue["end"] and "note" not in r:
                top=s["y"]+s["height"]/2>raw.shape[0]*.78
                margin=round(H*.077 if stop else H*.045)
                left=(W-layer.shape[1])//2
                positions=[margin,H-margin-layer.shape[0]]
                if not top:positions.reverse()
                if r["phase"] in ("result","outro"):
                    x,y,rw,rh=s["proof"]["rect"]
                    z,dx,dy=r["camera"]
                    k=W/raw.shape[1]
                    box=[(x*z-dx)*k,(y*z-dy)*k,((x+rw)*z-dx)*k,((y+rh)*z-dy)*k]
                    if stop and b>a:
                        if box[1]<b and box[3]>a:raise ValueError("Notice covers evidence")
                        if box[1]>=b:box[1],box[3]=box[1]-b+a,box[3]-b+a
                    positions=[v for v in positions if not intersects(box,(left,v,left+layer.shape[1],v+layer.shape[0]))]
                    if not positions:raise ValueError("Subtitle covers evidence")
                paste(image,layer,left,positions[0],1)
        cached=key
        pipe.write(memoryview(image))

def inspect_frames(rows,ss,w,h):
    errors=[]
    clicks=set()
    k=min(1080/min(w,h),3840/max(w,h))
    W,H=round(w*k/2)*2,round(h*k/2)*2
    k=W/w
    for i,r in enumerate(rows):
        if "note" in r:continue
        s=ss[r["step"]-1]
        if r.get("event")=="click":
            clicks.add(r["step"])
            if "cursor" in r and math.dist(r["cursor"],(s["x"],s["y"]))>1:errors.append([i,"miss"])
        if "cursor" in r:
            z,a,b=r["camera"]
            x,y=r["cursor"]
            x,y=(x*z-a)*k,(y*z-b)*k
            if not (0<=x<W and 0<=y<H):errors.append([i,"offscreen"])
            elif path_limit(r,w,h)<1-1e-7:errors.append([i,"cursor margin"])
            size=r.get("cursorSize",1)*min(W,H)/1080
            if "tip" in r and intersects(r["tip"],(x-6,y-6,x+47*size,y+60*size)):errors.append([i,"overlap"])
        if "tip" in r:
            l,t,u,v=r["tip"]
            if min(l,t,W-u,H-v)<0:errors.append([i,"clipped"])
    for s in ss:
        if s["id"] not in clicks:errors.append([s["id"],"missing click"])
        times=s.get("input_times") or [e["t"] for e in s.get("inputs",[])]
        count=len(times)
        if count and len({r["image"] for r in rows if r["step"]==s["id"] and r["phase"]=="typing" and r["source"]>=times[0]})<count:
            errors.append([s["id"],"missing input frame"])
    return dict(frames=len(rows),clicks=len(clicks),issues=errors)

def preflight(rows,w,h):
    scale=min(1080/min(w,h),3840/max(w,h))
    W,H=round(w*scale/2)*2,round(h*scale/2)*2
    for row in rows:
        if "note" not in row or row["elapsed"]!=0:continue
        note=row["note"]
        if note.get("position","center") not in ("top","center","bottom"):raise ValueError("Invalid position")
        layer=card(note["text"],note.get("bg","#CA2539"),note.get("fg","#FFFFFF"),
                   round(min(W,H)/1080*49),int(W*.9),"")
        if layer.shape[0]>H-12 or layer.shape[1]>W-12:
            raise ValueError("안내 문구가 화면을 벗어납니다. 두 개 이상의 멘트로 나눠 주세요.")

def captions(rows,ss):
    cues=[]
    voiced=set()
    for i,r in enumerate(rows):
        s=ss[r["step"]-1]
        result=r.get("phase") in ("result","outro") and bool(s.get("result"))
        key=("hold",r.get("parent_frame")) if "note" in r else (r["step"],result)
        if not cues or key!=last or r.get("elapsed")==0:
            text=r["note"]["text"] if "note" in r else s["result" if result else "text"]
            cues.append(dict(start=i,end=i+1,text=" ".join(text.split()),voice="note" not in r and key not in voiced,step=r["step"]))
            voiced.add(key)
        cues[-1]["end"]=i+1
        last=key
    # Keep the action subtitle off the closing confirmation.
    if cues and "ending" in rows[-1] and cues[-1]["voice"] and not ss[-1].get("result"):
        cues[-1]["end"]=max(cues[-1]["start"]+1,len(rows)-sum("ending" in r and "note" not in r for r in rows))
    return cues

def pace_voice(out,rows,ss):
    import providers,wave
    # 자막을 먼저 읽어 실제 음성 길이를 측정한 뒤 짧은 장면에만 여유 시간 추가
    cues=[c for c in captions(rows,ss) if c["voice"]]
    if providers.render(out,cues,None,ffmpeg())!="Windows":raise ValueError("Local speech unavailable")
    for i,c in reversed(list(enumerate(cues))):
        with wave.open(str(out/("line%d.wav"%i))) as f:
            seconds=f.getnframes()/f.getframerate()
        extra=math.ceil(seconds*FPS/1.16)+10-(c["end"]-c["start"])
        end=c["end"]
        # 마지막 설명이 끝나면 반복되는 정지 화면만 줄이고 커서가 사라지는 구간은 보존
        if rows[end-1]["phase"]=="outro" and not ss[-1]["options"]["labels"]:
            count=min(130,max(0,-extra),sum(r["phase"]=="outro" for r in rows)-1)
            if count:del rows[end-count:end]
        if extra>0:
            rows[end:end]=[dict(rows[end-1],event="") for _ in range(extra)]
    for i,r in enumerate(rows):r["base"]=i
    return cues


def soundtrack(out,rows,ss,plan=None,choose=False,prepared=None):
    import wave,providers,voices
    rate=22050
    cues=captions(rows,ss)
    def stamp(n):
        ms=round(n*1000/FPS)
        return "%02d:%02d:%02d,%03d"%(ms//3600000,ms//60000%60,ms//1000%60,ms%1000)
    text="".join(f"{i+1}\n{stamp(c['start'])} --> {stamp(c['end'])}\n{c['text']}\n\n" for i,c in enumerate(cues))
    sub=out/"guide.srt"
    sub.write_bytes(text.encode("utf-8-sig"))
    assert sub.read_text("utf-8-sig")==text
    import html
    vtt="WEBVTT\n\n"+"".join(
        f"{stamp(c['start']).replace(',','.')} --> {stamp(c['end']).replace(',','.')}\n{html.escape(c['text'])}\n\n"
        for c in cues)
    track_file=out/"guide.vtt"
    track_file.write_bytes(vtt.encode("utf8"))
    if track_file.read_text("utf8")!=vtt:raise IOError(track_file)
    mode=ss[0]["options"].get("narration",True)
    if not mode:return
    flags=dict(cwd=out,creationflags=subprocess.CREATE_NO_WINDOW)
    lines=[c for c in cues if c["voice"]]
    if not lines:return
    # 수동 선택은 이번 재합성에만 적용하며 거절하면 기본 음성도 만들지 않는다.
    if prepared is not None:
        selected="Windows"
        for cue,original in zip(lines,prepared,strict=True):
            if cue["text"]!=original["text"]:raise ValueError("Narration changed")
            for key in ("profile","provider","model","speaker","rate"):cue[key]=original[key]
    elif choose:
        texts=[c["text"] for c in lines]
        decision=voices.choose(texts,out)
        if not decision:return
        selected=decision[0]
        if selected=="Windows":providers.render(out,lines,None,ffmpeg())
        else:
            voices.prepare(out,texts,decision,ffmpeg())
            for c in lines:c.update(provider=selected,speaker=getattr(decision[2],"voice",None))
    else:
        selected=providers.render(out,lines,plan,ffmpeg())
        if not selected:return
    track=bytearray(round(len(rows)*rate/FPS)*2)
    for i,c in enumerate(lines):
        if c.get("provider")=="mute":
            c.update(voice=False,status="caption only: requested")
            continue
        file="line%d.wav"%i
        with wave.open(str(out/file)) as f:
            assert (f.getframerate(),f.getnchannels(),f.getsampwidth())==(rate,1,2)
            samples=np.frombuffer(f.readframes(f.getnframes()),dtype="<i2")
        active=np.flatnonzero(np.abs(samples.astype(float))>100)
        if not len(active):raise ValueError("Silent narration")
        raw=samples[max(0,active[0]-220):min(len(samples),active[-1]+1600)].tobytes()
        start=round((c["start"]+3)*rate/FPS)
        cap=round((c["end"]-2)*rate/FPS)-start
        if cap<rate*.45 or len(raw)>2*cap*1.28:
            c["status"]="caption only: short scene"
            continue
        if len(raw)>cap*2:
            raw=subprocess.check_output([ffmpeg(),"-loglevel","error","-f","s16le","-ar",str(rate),"-ac","1","-i","-","-af","atempo=%.5f"%(len(raw)/(2*cap)*1.04),"-f","s16le","-"],input=raw,**flags)
        if len(raw)>2*cap:raise ValueError("Speech exceeds scene")
        # 자막마다 음성 크기를 맞추고 16비트 샘플 경계에 맞춰 삽입
        wave_data=np.frombuffer(raw,dtype="<i2").astype(float)
        level=np.sqrt(np.mean(wave_data**2))
        gain=min(4,4250/max(1,level),27000/max(1,np.abs(wave_data).max()))
        raw=np.clip(wave_data*gain,-32767,32767).astype("<i2").tobytes()
        track[2*start:2*start+len(raw)]=raw
        c.update(firstSample=start,lastSample=start+len(raw)//2)
    write(out/"speech.json",dict(rate=rate,cues=cues,provider=selected))
    subprocess.run([ffmpeg(),"-loglevel","error","-n","-i","guide.mp4","-f","s16le","-ar",str(rate),"-ac","1","-i","-","-i","guide.srt","-map","0:v","-map","1:a","-map","2:s","-c:v","copy","-c:a","aac","-af","aresample=48000,alimiter=limit=0.70:level=0:latency=1","-b:a","128k","-c:s","mov_text","-metadata:s:s:0","language=kor","-disposition:s:0","0","-metadata:s:a:0","language=kor","-movflags","+faststart","narrated.mp4"],input=track,check=True,**flags)

def check_motion(report,rows,ss,folder):
    # 커서나 확대 효과로 생긴 움직임을 제외하고 원본에서 클릭 전후의 변화 확인
    groups={s["id"]:[] for s in ss}
    for r in rows:
        if "note" not in r:groups[r["step"]].append(r)
    for step,part in groups.items():
        click=next((i for i,r in enumerate(part) if r.get("event")=="click"),None)
        if click is None:continue
        opts=ss[step-1]["options"]
        if opts["pointer"]!="none" and (not part[click].get("cursor") or part[click].get("opacity",0)<.9):
            report["issues"].append([step,"missing pointer"])
        ids=list(dict.fromkeys(r["image"] for r in part[click:] if r["phase"]!="outro"))
        if not visible_change(folder,ids):
            report["issues"].append([step,"no visible response"])

def visible_change(folder,ids):
    if len(ids)<2:return False
    for i in [ids[0],ids[-1]]:
        frame=cv.imread(str(folder/("%06d.png"%i)),cv.IMREAD_REDUCED_GRAYSCALE_2)
        if frame is None:raise ValueError("Missing capture")
        if i==ids[0]:before=frame
        elif np.count_nonzero(cv.absdiff(frame,before)>16)>=32:return True
    return False

def verify_output(out,rows,ss):
    path=out/"narrated.mp4"
    video=cv.VideoCapture(str(path))
    try:
        if min(video.get(cv.CAP_PROP_FRAME_WIDTH),video.get(cv.CAP_PROP_FRAME_HEIGHT))<1080 or abs(video.get(cv.CAP_PROP_FPS)-FPS)>.01 or video.get(cv.CAP_PROP_FRAME_COUNT)!=len(rows):
            raise ValueError("Check resolution, frame rate and duration")
    finally:
        video.release()
    audio=subprocess.check_output([ffmpeg(),"-v","error","-xerror","-i",str(path),"-map","0:a","-ar","22050","-f","s16le","-"])
    pcm=np.frombuffer(audio,dtype="<i2")
    levels=[]
    for cue in captions(rows,ss):
        if not cue["voice"]:continue
        samples=pcm[round(cue["start"]*22050/FPS):round(cue["end"]*22050/FPS)]
        # 자막이 나타난 뒤 0.35초 이내에 음성이 시작하고 자막이 사라지기 전에 끝나는지 확인
        active=np.flatnonzero(np.abs(samples.astype(float))>100)
        if len(active)<1102:raise ValueError("Missing speech")
        if active[0]>22050*.35 or active[-1]>=len(samples)-220:
            raise ValueError("Speech outside cue at frame "+str(cue["start"]))
        levels.append(float(20*np.log10(np.sqrt(np.mean(samples.astype(float)**2))/32768)))
    # 완성된 MP4에서 자막을 다시 추출해 합성에 사용한 대사와 순서대로 대조
    cmd=[ffmpeg(),"-v","error","-xerror","-i",str(path)]
    sub=subprocess.check_output(cmd+["-map","0:s:0","-f","srt","-"]).decode("utf8")
    if sub.splitlines()[2::4]!=[c["text"] for c in captions(rows,ss)]:raise ValueError("Subtitle mismatch")
    embedded=sub.replace("\r","").strip()
    def timing(text):
        return [int(v[:2])*3600000+int(v[3:5])*60000+int(v[6:8])*1000+int(v[9:]) for line in text.splitlines() if " --> " in line for v in line.split(" --> ")]
    original=timing((out/"guide.srt").read_text("utf-8-sig"))
    actual=timing(embedded)
    planned=[round(c[key]*1000/FPS) for c in captions(rows,ss) for key in ("start","end")]
    if original!=planned:raise ValueError("Captions outside planned frames")
    if len(original)!=len(actual) or any(abs(a-b)>1 for a,b in zip(original,actual)):
        raise ValueError("Subtitle timing mismatch")
    import re
    analysis=subprocess.run([ffmpeg(),"-hide_banner","-xerror","-i",str(path),"-af","ebur128=peak=true","-f","null","-"],stderr=subprocess.PIPE,check=True)
    summary=analysis.stderr.decode(errors="replace").split("Summary:")[-1]
    peak=float(re.search(r"Peak:\s+([-\d.]+) dBFS",summary)[1])
    loudness=float(re.search(r"I:\s+([-\d.]+) LUFS",summary)[1])
    if peak>-1 or not -26<=loudness<=-12:raise ValueError("Narration level outside range")
    write(out/"accessibility.json",dict(peak=peak,lufs=loudness,levels=levels,subtitles=len(captions(rows,ss))))
    return path

def export(folder,out,source_hash,ss,rows,data,parent,edits,expected=None):
    import moderation
    regions,review_file,review_hash=moderation.load(folder,source_hash,data)
    if expected and review_hash!=expected:raise ValueError("Moderation plan changed")
    if parent is not None:
        review_cues(read(folder.parent/review_file)["plan"],ss,[f for f in data if f["kind"]=="frame"],*data[0]["bounds"][2:])
        for row in rows:
            if "note" not in row and row["phase"] in ("result","outro"):
                step=ss[row["step"]-1]
                row.update(image=step["proof"]["frame"],source=step["observed"])
    transitions.exclude_masked(rows,regions)
    for s in ss:s["notice"]=data[0].get("notice",[0,0])
    fit_path(rows,*data[0]["bounds"][2:],steps=ss)
    layout(rows,ss,*data[0]["bounds"][2:])
    preflight(rows,*data[0]["bounds"][2:])
    out.mkdir(parents=True,exist_ok=False)
    prepared=None
    if parent is None and ss[0]["options"]["narration"]:
        try:
            prepared=pace_voice(out,rows,ss)
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            write(out/"audio-error.json",dict(error=type(exc).__name__))
            raise
    start=data[0]["t"]
    cuts=group(rows,ss,start)
    report=inspect_frames(rows,ss,*data[0]["bounds"][2:])
    check_motion(report,rows,ss,folder)
    check_results(report,rows,ss,*data[0]["bounds"][2:])
    report["scrollFrames"]=sum("scroll" in r for r in rows)
    report["maskRegions"]=len(regions)
    for r in rows:
        if r.get("event")!="click":continue
        s=ss[r["step"]-1]
        if any(a<=r["image"]<=b and x<=s["x"]<x+w and y<=s["y"]<y+h for a,b,x,y,w,h,*_ in regions):
            report["issues"].append([s["id"],"mask covers click"])
    write(out/"quality.json",report)
    if report["issues"]:raise ValueError("Review quality.json before rendering")
    write(out/"frames.json",rows)
    write(out/"timeline.json",cuts)
    video=out/"guide.mp4"
    size=encode(video,folder,rows,ss,*data[0]["bounds"][2:],regions)
    doc=dict(schema=2,moderation=review_file,moderation_sha256=review_hash,renderer_sha256=digest(Path(__file__)),fps=FPS,frame_count=len(rows),size=list(size),source=str(folder),
             source_sha256=source_hash,start_ms=start,end_ms=data[-1]["t"],steps=ss,parent=parent,
             edits=edits,sha256={f:digest(out/f) for f in ("timeline.json","frames.json","guide.mp4")})
    write(out/"story.json",doc)
    review(out,cuts,doc)
    effects=[dict(step=s["id"],direction=s.get("direction"),pace=s.get("pace"),graphic=s["options"].get("graphic","plain"),motion=s["options"]["motion"],pointer=s["options"]["pointer"]) for s in ss]
    intervals=[]
    for i,row in enumerate(rows):
        if "graphic" not in row or "note" in row:continue
        g=row["graphic"]
        if not intervals or intervals[-1]["end"]!=i or intervals[-1]["effect"]!=g["effect"] or intervals[-1]["step"]!=row["step"] or not g["elapsed"]:
            intervals.append(dict(first=i,effect=g["effect"],step=row["step"],end=i))
        intervals[-1]["end"]=i+1
    write(out/"motion.json",dict(fps=FPS,steps=effects,intervals=intervals))
    try:
        soundtrack(out,rows,ss,prepared=prepared)
        if ss[0]["options"]["narration"]:video=verify_output(out,rows,ss)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        write(out/"audio-error.json",dict(error=type(exc).__name__))
        raise
    print(json.dumps(dict(video=str(video),frames=len(rows),seconds=len(rows)/FPS)))

def review(out,cuts,doc):
    html=Path(__file__).with_name("review.html").read_text("utf8")
    frames=read(out/"frames.json")
    data=dict(name=out.name,fps=FPS,cuts=cuts,captions=captions(frames,doc["steps"]),frames=[r["source"]-doc["start_ms"] for r in frames])
    text=html.replace("/*STORY*/",json.dumps(data,ensure_ascii=False).replace("<","\\u003c"))
    page=out/"review.html"
    with page.open("x",encoding="utf8") as f:f.write(text)
    if page.read_text("utf8")!=text: raise IOError(page)

def finish(folder,out,marks,prefs,overrides):
    data,frames,hashes=source(folder)
    ss=scenes(data,marks)
    from prefs import valid,DEFAULTS
    if set(overrides)-{str(s["id"]) for s in ss}:raise ValueError("Unknown step")
    for s in ss:
        change=dict(overrides.get(str(s["id"]),{}))
        anchor=change.pop("anchor",.14)
        if type(anchor) not in (int,float) or not 0<=anchor<=1: raise ValueError("Anchor")
        s["anchor"]=anchor
        title=change.pop("caption",s["text"])
        if type(title)!=str or not 0<len(title.strip())<=64:raise ValueError("Caption")
        s["text"]=title
        s["options"]=valid({**DEFAULTS,**prefs,**change})
        if min(s["width"],s["height"])<=0:raise ValueError("Target dimensions")
    import moderation
    regions,name,review=moderation.load(folder,hashes,data)
    review_cues(read(folder.parent/name)["plan"],ss,frames,*data[0]["bounds"][2:])
    rows=base_plan(ss,frames,data)
    transitions.plan(folder,rows,ss,frames,regions)
    export(folder,out,hashes,ss,rows,data,None,[],review)

def revise(old,out,edits):
    doc=read(old/"story.json")
    if not edits or doc["fps"]!=FPS or doc.get("renderer_sha256") not in (digest(Path(__file__)),"57a876202eeaad8a5ba145386921d2b13043ac6210d46d93bc15d02078114c22","9433c8f784cf1216e7fcff0302ebe9bcc43c1456088ff762bb1b19ea1c7ac0f7","6b1e29cd5081f37f9cd668983b2f6bb3225efc1a0620a70c0c7f58650bf595f7","ed35b0f38f62fdb90ea1bb404e1943a0512e3707ae7c9d79a29b6d8fef79b5ab","ae88c90ecc86fd6e48bc6ed490ec5b9f3cdea4ead2caf6895cbb917de80a1632","e29b1c19e29787348b28116cd3779e062b42c41d3fab1ae933d6c9fd7da0b365","af28e2e0b8384f125181ebd21a1c9ac34867fb0466b1713cc3d54c99f47565a0","f4f8e1684bee9bd479c62979885a4b1ab788d3a992b9218082ae6ad6ad7a5771","56970152e1cdf45e7894daa81acbc00ed5c3c6823cd04ab0a63c495c238a0924","4564af22f9c66f5252b4898dc2a5636e3f8422cd6c0748fc005ee0fab5be3f69","1d4667c8857727721ccb55156f908072fe6e213da606586e157e22e056c5b0bc","ed3aa7eff698f1e4d394ecde469255df4744037ef9324a77ff9f13d8c2484ba1"):raise ValueError("Empty edit or unsupported version")
    for name in ("frames.json","timeline.json","guide.mp4"):
        if digest(old/name)!=doc["sha256"][name]:raise ValueError("Changed parent "+name)
    folder=old.parent/"take"
    if folder.resolve()!=Path(doc["source"]).resolve():raise ValueError("Source mismatch")
    data,frames,hashes=source(folder)
    if hashes!=doc["source_sha256"]:raise ValueError("Changed recording")
    parent=dict(path=str(old),sha256=digest(old/"story.json"))
    original=read(old/"frames.json")
    for edit in edits:
        index=tick(edit["at"])
        if not 0<=index<len(original):raise ValueError("Edit outside video")
        ref=original[index]
        edit.update(parent_frame=index,source_ms=ref["source"],step=ref["step"],parent_elapsed=ref.get("elapsed"))
    rows=timeline(original,edits,*data[0]["bounds"][2:])
    export(folder,out,hashes,doc["steps"],rows,data,parent,edits)
