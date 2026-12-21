"""Local host workflow only. No recording commands exposed by MCP."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import json, re, time, uuid
from prefs import current, valid, external, parse

def job(key):
    if not re.fullmatch("[0-9a-f]{32}",key):raise ValueError("Invalid job")
    folder=external(Path.home()/"Videos"/"ComputerUsePresenter"/key)
    if not folder.is_dir():raise ValueError("Unknown job")
    for path in folder.rglob("*"):
        external(path)
    return folder

def new():
    key=uuid.uuid4().hex
    folder=external(Path.home()/"Videos"/"ComputerUsePresenter"/key)
    folder.mkdir(parents=True,exist_ok=False)
    print(key)

def seal(take,cancel=False):
    if cancel:(take/"cancel").touch()
    (take/"stop").touch()
    for i in range(120):
        rows=(take/"timeline.jsonl").read_text("utf8").splitlines()
        if rows and '"kind": "end"' in rows[-1]:
            if cancel:return
            if (take/"cancel").exists() or json.loads(rows[-1]).get("status")!="completed":raise ValueError("Recording not completed")
            import story
            data,frames,_=story.source(take)
            story.scenes(data,[story.read(take/("mark%05d.json"%i)) for i in range(1,1+len(list(take.glob("step*.json"))))])
            return
        time.sleep(.1)
    raise RuntimeError("Recorder not closed")

def render(folder,args):
    import story
    take=folder/"take"
    if not (take/"stop").is_file():raise ValueError("Stop first")
    if (take/"cancel").exists():raise ValueError("Cancelled recording")
    end=json.loads((take/"timeline.jsonl").read_text("utf8").splitlines()[-1])
    if end.get("status")!="completed" or end.get("kind")!="end":raise ValueError("Incomplete or legacy recording")
    marks=[story.read(take/("mark%05d.json"%i)) for i in range(1,1+len(list(take.glob("step*.json"))))]
    if set(args)-{"options","steps"}:raise ValueError("Unknown rendering parameter")
    if "options" not in args:raise ValueError("Confirm options first")
    options=valid(args["options"])
    story.finish(take,folder/("guide-"+uuid.uuid4().hex[:12]),marks,options,args.get("steps",{}))

def revise(folder,ver,edits):
    import story
    if not re.fullmatch("guide-[a-f0-9]{12}",ver):raise ValueError("Version")
    story.revise(folder/ver,folder/("guide-"+uuid.uuid4().hex[:12]),edits)

def finish_local(folder,preset=None):
    from dialogs import prompt
    from prefs import save,PRESETS
    baseline=current()
    defaults=dict(PRESETS[preset] if preset else baseline)
    (folder/"options-requested").touch(exist_ok=False)
    import moderation
    banner=moderation.Choice(folder)
    action,values=prompt(defaults=defaults,banner=banner if banner.items else None)
    if action=="timeout":
        options=defaults
    elif action=="accept":
        options=save(valid(values),baseline)
    else:
        print("render_cancelled",action)
        return
    banner.commit()
    print("local_options",action,flush=True)
    render(folder,dict(options=options))

def capture(action,folder,args):
    import record
    take=folder/"take"
    if action=="check":
        cam=record.Camera(args[0])
        name=folder/("check-"+uuid.uuid4().hex+".png")
        if not record.cv2.imwrite(str(name),cam.read()):raise IOError()
        print(cam.rect,name)
    elif action in ("record","step","box","mark"):
        getattr(record,action)(take,*args)
    elif action in ("stop","cancel"):
        seal(take,action=="cancel")
        if action=="cancel":return print("cancelled")
        if (take/"timeline.jsonl").exists():
            import moderation,story
            data,_,key=story.source(take)
            moderation.load(take,key,data)
        if list(args)==["--mcp"]:
            (folder/"options-requested").touch(exist_ok=False)
            return print("ready_for_presenter_finish")
        if len(args)>1:raise ValueError("One preset only")
        finish_local(folder,args[0] if args else None)
    else:raise ValueError("Action")

def main(action,*args):
    if action=="guide":
        return print(Path(__file__).with_name("guide.json").read_text("utf8"))
    if action=="new":return new()
    if action=="build":
        import record
        return print(record.overlay())
    folder=job(args[0])
    if action in ("audit","moderate"):
        import moderation
        take=folder/"take"
        if action=="audit":
            if not (take/"stop").exists():seal(take)
            return moderation.audit(take)
        return moderation.register(take,parse(sys.stdin.buffer.read().decode("utf-8-sig")))
    if action=="render":return render(folder,parse(sys.stdin.read() or "{}"))
    if action=="revise":return revise(folder,args[1],parse(sys.stdin.read()))
    capture(action,folder,args[1:])

if __name__=="__main__":main(*sys.argv[1:])
