"""Draw presentation accents in output pixels."""
import cv2 as cv
import numpy as np

def draw(im,rect,mode,progress,opacity,q,color):
    if mode=="plain" or opacity<=0:return
    x,y,right,bottom=rect
    if right<=x or bottom<=y:return
    pad=max(4,round(14*q))
    left,top=max(0,x-pad),max(0,y-pad)
    roi=im[top:bottom+pad,left:right+pad]
    if not roi.size:return
    layer=roi.copy()
    x,right,y,bottom=x-left,right-left,y-top,bottom-top
    stroke=max(2,round(4*q))
    length=round(min(36*q,(right-x)*.32,(bottom-y)*.36)*progress)
    if mode=="brackets":
        for a,dx in [(x,1),(right,-1)]:
            for b,dy in [(y,1),(bottom,-1)]:
                pts=np.array([(a+dx*length,b),(a,b),(a,b+dy*length)],np.int32)
                cv.polylines(layer,[pts],False,(17,17,17),stroke+3,cv.LINE_AA)
                cv.polylines(layer,[pts],False,color,stroke,cv.LINE_AA)
    elif mode=="underline":
        start=(x,bottom+stroke)
        end=(x+round((right-x)*progress),bottom+stroke)
        cv.line(layer,start,end,(25,25,25),stroke+4,cv.LINE_AA)
        cv.line(layer,start,end,color,stroke,cv.LINE_AA)
    elif mode=="orbit":
        center=((x+right)//2,(y+bottom)//2)
        axes=((right-x)//2+stroke,(bottom-y)//2+stroke)
        for angle in (-110,70):
            cv.ellipse(layer,center,axes,0,angle,angle+165*progress,color,stroke,cv.LINE_AA)
    cv.addWeighted(layer,opacity,roi,1-opacity,0,roi)
