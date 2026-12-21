import importlib,sys,json,shutil
from pathlib import Path
def diagnose():
    checks={"python":sys.version_info>=(3,11),"windows":sys.platform=="win32"}
    for name in ("tkinter","numpy","cv2","PIL.Image"):
        try:importlib.import_module(name);checks[name]=True
        except (ImportError,OSError):checks[name]=False
    import subprocess
    try:
        import story
        enc=subprocess.check_output([story.ffmpeg(),"-hide_banner","-encoders"],stderr=subprocess.STDOUT,timeout=10)
        checks.update(h264=b"libx264 " in enc,aac=b" aac " in enc)
    except (ImportError,OSError,RuntimeError,subprocess.SubprocessError):checks["ffmpeg"]=False
    import os
    checks["csc"]=any((Path(os.environ.get("WINDIR","C:/Windows"))/"Microsoft.NET"/n/"v4.0.30319/csc.exe").is_file() for n in ("Framework64","Framework"))
    checks["font"]=Path("C:/Windows/Fonts/malgunbd.ttf").is_file()
    return checks
if __name__=="__main__":
    status=diagnose()
    print(json.dumps(status))
    sys.exit(int(not all(status.values())))
