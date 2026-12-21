"""Interpolate measured vertical page movement, never unrelated page loads."""
import bisect
import math
import cv2 as cv
import numpy as np


def displacement(a,b):
    h,w=a.shape
    band=max(12,h//12)
    scores=[]
    for y in (h//4,h-band-8,h//2):
        patch=a[y:y+band,w//5:4*w//5]
        if patch.std()<5:continue
        score=cv.matchTemplate(b[:,w//5:4*w//5],patch,cv.TM_CCOEFF_NORMED)
        scores.append((score.max(),y-int(score.argmax())))
    score,dy=max(scores,default=(0,0))
    return dy if score>.95 else None


def measure(folder,first,last):
    # 상단 고정 메뉴 아래에서 같은 내용이 이동한 거리를 원본 픽셀 단위로 계산
    def gray(i):
        return cv.imread(str(folder/("%06d.png"%i)),cv.IMREAD_GRAYSCALE)
    a=initial=gray(first)
    points=[(0,first)]
    for i in range(first+1,last+1):
        b=gray(i)
        dy=displacement(a,b)
        if dy is None:return
        a=b
        if dy:points.append((points[-1][0]+dy,i))
    total=points[-1][0]
    if len(points)<5 or abs(total)<len(a)*.25:return
    if any((y-x)*total<=0 for (x,_),(y,_) in zip(points,points[1:])):return
    changed=cv.absdiff(initial,gray(points[-1][1]))>10
    moving=np.flatnonzero(changed.mean(axis=1)>.25)
    if not len(moving):return
    top=int(moving[0])
    if top>len(a)*.45 or any(abs(y-x)>=len(a)-top for (x,_),(y,_) in zip(points,points[1:])):return
    return top,points


def plan(folder,rows,steps,frames,regions):
    times=[f["t"] for f in frames]
    for s in steps:
        part=[r for r in rows if r["step"]==s["id"]]
        change=[r for r in part if r["phase"]=="change"]
        if not change:continue
        first=max(0,bisect.bisect_right(times,max(s["t"],s["click"]-400))-1)
        last=bisect.bisect_right(times,s["observed"])-1
        if last<=first:continue
        # 클릭 직후 마크가 도착하기 전에 시작된 전환도 포함
        if "input" not in s:
            for r in part:
                if r["phase"] in ("guide","press"):
                    r["image"]=min(r["image"],first)
        masked=any(a<=last and b>=first for a,b,*_ in regions)
        if not masked and "input" not in s and last-first<=90 and s["options"]["motion"]!="steady":
            path=measure(folder,first,last)
            if path:
                interpolate(change,*path)
                continue
        # 페이지 이동 중 내용이 거의 없는 로딩 화면만 건너뛰고 입력 과정은 유지
        cache={}
        for r in change:
            i=r["image"]
            if i<=first or i>=last:continue
            if i not in cache:
                small=cv.imread(str(folder/("%06d.png"%i)),cv.IMREAD_REDUCED_GRAYSCALE_8)
                cache[i]=small[len(small)//4:].std()<9
            if cache[i]:r["image"]=last if "input" in s else first
        for r in part:
            if r["phase"] in ("result","outro") and r["image"]<last:
                i=r["image"]
                if i not in cache:
                    small=cv.imread(str(folder/("%06d.png"%i)),cv.IMREAD_REDUCED_GRAYSCALE_8)
                    cache[i]=small[len(small)//4:].std()<9
                if cache[i]:r["image"]=last


def interpolate(change,top,points):
    # 위치가 인접한 두 원본 프레임으로 새로 드러나는 부분까지 채울 수 있을 때만 보간
    distances=[abs(y) for y,_ in points]
    for j,r in enumerate(change):
        pos=distances[-1]*(.5-.5*math.cos(math.pi*(j+1)/len(change)))
        n=max(1,bisect.bisect_left(distances,pos))
        a,i=points[n-1]
        b,k=points[n]
        shift=round(math.copysign(pos,b))-a
        r.update(image=i,scroll=[top,k,shift,b-a])


def exclude_masked(rows,regions):
    # 재편집에서 새 가림 범위가 두 원본 사이에 걸리면 해당 전환 전체의 보간 해제
    blocked={r["step"] for r in rows if "scroll" in r and any(
        a<=r["scroll"][1] and b>=r["image"] for a,b,*_ in regions)}
    for r in rows:
        if r["step"] in blocked and "scroll" in r:
            _,other,shift,total=r.pop("scroll")
            if abs(shift)*2>=abs(total):r["image"]=other


def translate(a,b,scroll):
    top,_,dy,total=scroll
    h,w=a.shape[:2]
    side=round(w*.89)
    out=(a if abs(dy)*2<abs(total) else b).copy()
    end=h-dy if dy>0 else top-dy
    lo,hi=sorted((top if dy>0 else h,end))
    out[lo:hi,:side]=a[lo+dy:hi+dy,:side]
    lo,hi=sorted((end,h if dy>0 else top))
    out[lo:hi,:side]=b[lo+dy-total:hi+dy-total,:side]
    # 고정 메뉴와 스크롤 영역의 경계에서 배경이 갑자기 끊기지 않도록 혼합
    if w>=1000:
        left=side-round(.055*w)
        weight=np.linspace(0,1,side-left,dtype=np.float32)[None,:,None]
        fixed=a if abs(dy)*2<abs(total) else b
        roi=out[top:,left:side]
        roi[:]=roi*(1-weight)+fixed[top:,left:side]*weight
    return out
