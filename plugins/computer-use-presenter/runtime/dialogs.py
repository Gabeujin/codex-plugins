"""Local dialogs only. The capture gate never accepts a timeout."""
import time
from prefs import FIELDS, valid

def prompt(title=None, defaults=None, seconds=30, banner=None):
    import tkinter as tk
    from tkinter import ttk
    start=title is not None
    win=tk.Tk()
    win.withdraw()
    win.title("Computer Use Presenter")
    win.attributes("-topmost",True)
    box=ttk.Frame(win,padding=24)
    box.pack(fill="both",expand=True)
    heading="작업을 시작합니다" if start else "영상 생성 옵션"
    ttk.Label(box,text=heading,font=("Malgun Gothic",16,"bold")).pack(anchor="w")
    info=ttk.Label(box,wraplength=430)
    info.pack(anchor="w",pady=12)
    result=("cancel",None)
    timer=None
    fields={}
    choices={"typing":{"character":"한 글자씩","whole":"한 번에"},
             "selection":{"explicit":"선택 과정 강조","compact":"간결하게"},
             "graphic":{"brackets":"포커스 코너","underline":"밑줄","orbit":"궤도","plain":"기본 테두리"}}
    choices["motion"]={"smooth":"부드럽게","cinematic":"영화처럼","steady":"동작 줄이기"}
    if not start:
        for key,spec in FIELDS.items():
            row=ttk.Frame(box)
            row.pack(fill="x",pady=1)
            ttk.Label(row,text=spec["title"]).pack(side="left")
            value=defaults[key]
            if spec["type"]=="boolean":
                var=tk.BooleanVar(value=value)
                widget=ttk.Checkbutton(row,variable=var)
            else:
                var=tk.StringVar(value=choices.get(key,{}).get(value,str(value)))
                if "enum" in spec:
                    widget=ttk.Combobox(row,textvariable=var,values=list(choices[key].values()) if key in choices else spec["enum"],state="readonly",width=16)
                else:
                    widget=ttk.Entry(row,textvariable=var,width=19)
            widget.pack(side="right")
            fields[key]=var
        gallery=ttk.Frame(box)
        gallery.pack(fill="x",pady=2)
        for icon,key in zip(("⌜ ⌟","▁","◎","□"),("brackets","underline","orbit","plain")):
            title=choices["graphic"][key]
            ttk.Button(gallery,text=icon+" "+title,command=lambda v=title:fields["graphic"].set(v)).pack(side="left",expand=True,fill="x")
    if banner is not None and not start:
        def select_banner():
            pause()
            try:
                label=banner.choose(win)
                if label:info.configure(text=label)
            except (ValueError,OSError):
                info.configure(text="선택한 자료를 적용하지 못했습니다. 기존 처리 방식을 유지합니다.")
        ttk.Button(box,text="배너 처리 선택 · "+str(len(banner.items))+"개 영역",command=select_banner).pack(fill="x")
    def finish(action):
        nonlocal result
        values=None
        if action=="accept":
            try:
                values=valid({k:float(v.get()) if FIELDS[k]["type"]=="number" else ({label:key for key,label in choices[k].items()}[v.get()] if k in choices else v.get()) for k,v in fields.items()})
            except (ValueError,OverflowError):
                info.configure(text="숫자와 허용 범위를 확인해 주세요.")
                return
        result=(action,values)
        if timer is not None:win.after_cancel(timer)
        win.destroy()
    buttons=ttk.Frame(box)
    buttons.pack(fill="x",pady=(16,0))
    yes=ttk.Button(buttons,text="예" if start else "저장하고 만들기",command=lambda:finish("yes" if start else "accept"))
    yes.pack(side="right")
    no=ttk.Button(buttons,text="아니오" if start else "취소",command=lambda:finish("decline"))
    no.pack(side="right",padx=8)
    if not start:
        def reduce_motion():
            for key,value in (("motion",choices["motion"]["steady"]),("pointer","none"),("curve","0"),("labels",True)):
                fields[key].set(value)
        ttk.Button(buttons,text="동작 줄이기",command=reduce_motion).pack(side="left")
    win.protocol("WM_DELETE_WINDOW",lambda:finish("cancel"))
    win.bind("<Escape>",lambda e:finish("cancel"))
    if start:
        info.configure(text=f"‘{title}’ 창을 녹화할까요?\n예를 선택해야 녹화가 시작됩니다. 응답이 없으면 취소됩니다.")
    else:
        info.configure(text=f"입력이 없으면 {seconds}초 뒤 표시된 기본값으로 영상을 만듭니다.\n설정을 조작하면 자동 제작이 멈춥니다.")
    win.update_idletasks()
    x=max(0,(win.winfo_screenwidth()-win.winfo_reqwidth())//2)
    y=max(0,(win.winfo_screenheight()-win.winfo_reqheight())//2)
    win.geometry(f"+{x}+{y}")
    win.deiconify()
    win.wait_visibility()
    no.focus_set()
    deadline=time.monotonic()+seconds
    def pause(event=None):
        nonlocal deadline
        if not start and deadline is not None:
            deadline=None
            info.configure(text="자동 제작을 멈췄습니다. 설정을 저장하거나 취소해 주세요.")
    def tick():
        nonlocal timer
        timer=None
        if deadline is None:return
        remain=deadline-time.monotonic()
        if remain<=0:
            finish("cancel" if start or not win.winfo_viewable() else "timeout")
            return
        if not start:win.title(f"영상 생성 옵션 · {int(remain)+1}초")
        timer=win.after(150,tick)
    for name in ("<KeyPress>","<ButtonPress>","<MouseWheel>","<Unmap>"):
        win.bind(name,pause,add="+")
    for var in fields.values():var.trace_add("write",lambda *_:pause())
    tick()
    win.mainloop()
    return result
