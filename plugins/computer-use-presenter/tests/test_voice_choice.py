import unittest,sys,os,io,json,base64
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
import voices

class Choice(unittest.TestCase):
    def test_skip(self):
        with patch.object(voices,"request_audio") as req:
            self.assertFalse(voices.prepare(None,["안내"],None,None))
            req.assert_not_called()
    def test_missing(self):
        with patch.dict(os.environ,{},clear=True),patch.object(voices,"build_opener") as op:
            for name in voices.SERVICES:
                with self.assertRaises(ValueError):voices.request_audio(name,"안내","calm")
            op.assert_not_called()
    def test_response(self):
        raw=b"RIFF0000WAVE"
        gem=json.dumps(dict(steps=[dict(type="model_output",content=[dict(type="audio",data=base64.b64encode(raw).decode())])])).encode()
        with patch.dict(os.environ,dict(GEMINI_API_KEY="test",OPENAI_API_KEY="test")),patch.object(voices,"build_opener") as op:
            for name,body in (("Gemini",gem),("OpenAI",raw)):
                op.return_value.open.return_value=io.BytesIO(body)
                self.assertEqual(voices.request_audio(name,"안내","calm",voices.VOICES[name][-1]),raw)
                req=op.return_value.open.call_args.args[0]
                payload=json.loads(req.data)
                actual=payload["voice"] if name=="OpenAI" else payload["generation_config"]["speech_config"][0]["voice"]
                self.assertEqual(actual,voices.VOICES[name][-1])
                self.assertNotIn("test",req.full_url)
                self.assertEqual(json.loads(req.data)["model"],voices.SERVICES[name])
    def test_no_fallback(self):
        with patch.object(voices,"request_audio",side_effect=ValueError) as req:
            with self.assertRaises(ValueError):voices.prepare(None,["a","b"],("Gemini","calm",None),None)
            req.assert_not_called()
            import tempfile,spend
            with tempfile.TemporaryDirectory() as tmp:
                batch=spend.Batch(Path(tmp)/"output",voices.SERVICES["Gemini"],"Kore","calm",["a","b"])
                batch.approve(2,2,1)
                with self.assertRaises(ValueError):voices.prepare(Path(tmp)/"output",["a","b"],("Gemini","calm",batch),None)
                req.assert_called_once()
    def test_auth_quota_timeout(self):
        from urllib.error import HTTPError
        for e,msg in [(HTTPError("x",401,"private",{},None),"authentication"),(HTTPError("x",429,"private",{},None),"quota"),(TimeoutError(),"network")]:
            with patch.dict(os.environ,{"OPENAI_API_KEY":"demo"}),patch.object(voices,"build_opener") as op:
                op.return_value.open.side_effect=e
                with self.assertRaisesRegex(ValueError,msg):
                    voices.request_audio("OpenAI","안내","calm")
                op.return_value.open.assert_called_once()

    def test_wrong_job(self):
        import tempfile,spend
        with tempfile.TemporaryDirectory() as tmp,patch.object(voices,"request_audio") as req:
            b=spend.Batch(Path(tmp)/"out",voices.SERVICES["Gemini"],"Kore","calm",["a"])
            b.approve(1,1,1)
            with self.assertRaises(ValueError):voices.prepare(Path(tmp)/"other"/"out",["a"],("Gemini","calm",b),None)
            req.assert_not_called()

    def test_dialog_decline(self):
        import tempfile,tkinter
        from tkinter import ttk,messagebox,simpledialog
        from unittest.mock import MagicMock
        for answer in [None,"0,0,0","1,10,1"]:
            buttons=[]
            win=MagicMock()
            win.mainloop.side_effect=lambda:buttons[0]()
            def button(*args,command,**kw):
                buttons.append(command)
                return MagicMock()
            with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"GEMINI_API_KEY":"demo"}),patch.object(voices,"request_audio") as req,patch.object(tkinter,"Tk",return_value=win),patch.object(tkinter,"Text"),patch.object(ttk,"Button",button),patch.object(ttk,"Label"),patch.object(ttk,"Frame"),patch.object(ttk,"Combobox") as box,patch.object(messagebox,"showwarning"),patch.object(messagebox,"askyesno",return_value=False) as confirm,patch.object(simpledialog,"askstring",return_value=answer):
                box.return_value.get.side_effect=[list(voices.STYLES)[0],"Kore"]
                self.assertIsNone(voices.choose(["안내"],Path(tmp)/"out"))
                req.assert_not_called()
                self.assertEqual(confirm.call_count,int(answer=="1,10,1"))
                self.assertEqual(win.after.call_count,2)
