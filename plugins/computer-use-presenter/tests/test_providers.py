import sys,os,tempfile,unittest,io,wave,json
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
import providers as p,voices

class Profiles(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out=Path(temp.name)/"out"
        self.out.mkdir()
        self.enterContext(patch.dict(os.environ,{"LOCALAPPDATA":temp.name,"GEMINI_API_KEY":"mock","OPENAI_API_KEY":"mock",
            "PRESENTER_COMPATIBLE_DEMO_HOST":"speech.example.invalid","PRESENTER_COMPATIBLE_DEMO_KEY":"mock"},clear=True))
        path=p.config_path()
        path.parent.mkdir()
        path.write_text(json.dumps(p.EXAMPLE),"utf8")
        self.lines=[dict(step=i+1,text=t) for i,t in enumerate(["처음","둘째","처음"])]
        self.plan={"default":"guide","steps":{"2":"intro"}}
        buf=io.BytesIO()
        with wave.open(buf,"wb") as f:
            f.setparams((1,2,22050,0,"NONE",""))
            f.writeframes(bytes(1024))
        self.wav=buf.getvalue()

    def test_default_no_settings(self):
        with patch.object(p,"profiles",side_effect=AssertionError):
            self.assertEqual([name for name,_ in p.route(self.lines,None)],["windows"]*3)

    def test_invalid(self):
        for plan in [{"default":"unknown"},{"steps":{"0":"intro"}},{"steps":{"4":"guide"}},{"approve":True}]:
            with self.assertRaises(ValueError):p.route(self.lines,plan)
        for item in [dict(service="Windows",rate=11),dict(service="OpenAI",model="custom",voice="one"),
                     dict(p.EXAMPLE["profiles"]["guide"],keyEnv="OPENAI_API_KEY"),
                     dict(p.EXAMPLE["profiles"]["intro"],apiKey="demo")]:
            with self.assertRaises(ValueError):p.validate(item)
        p.config_path().write_text('{"profiles":{},"profiles":{}}',"utf8")
        with self.assertRaises(ValueError):p.profiles()

    def test_aggregate_limits_and_cancel(self):
        selected=p.route(self.lines,self.plan)
        for answer in [None,"1,100,1","2,1,1","2,100,0","2,100,nan"]:
            with patch.object(p,"confirm",return_value=answer),patch.object(voices,"request_audio") as req:
                if answer is None:self.assertIsNone(p.cloud(self.out,self.lines,selected))
                else:
                    with self.assertRaises(ValueError):p.cloud(self.out,self.lines,selected)
                req.assert_not_called()

    def test_late_sensitive(self):
        selected=p.route(self.lines,self.plan)
        self.lines[-1]["text"]="api_key"
        with patch.object(p,"confirm") as ask,patch.object(voices,"request_audio") as req:
            with self.assertRaises(ValueError):p.cloud(self.out,self.lines,selected)
            ask.assert_not_called()
            req.assert_not_called()

    def test_mix_and_reuse(self):
        selected=p.route(self.lines,self.plan)
        with patch.object(p,"confirm",return_value="2,100,1") as ask,patch.object(voices,"request_audio",return_value=self.wav) as req:
            result=p.cloud(self.out,self.lines,selected)
            self.assertEqual(result,{0:self.wav,1:self.wav,2:self.wav})
            self.assertEqual([x.args[:2] for x in req.call_args_list],[("Gemini","처음"),("OpenAI","둘째")])
            self.assertEqual(p.cloud(self.out,self.lines,selected),result)
            ask.assert_called_once()
            self.lines[-1]["text"]="마지막"
            p.cloud(self.out,self.lines,selected)
            self.assertNotIn("처음",ask.call_args.args[1])
            self.assertEqual(req.call_count,3)

    def test_compatible(self):
        key="PRESENTER_COMPATIBLE_DEMO_KEY"
        profile=dict(service="Compatible",model="custom",voice="one",keyEnv=key,estimateMicros=50000)
        p.validate(profile)
        with patch.object(voices,"build_opener") as op,patch.object(p,"confirm",return_value="1,100,0.01") as ask:
            selected=[("custom",profile)]
            with self.assertRaises(ValueError):p.cloud(self.out,self.lines[:1],selected)
            op.assert_not_called()
            ask.return_value="1,100,0.05"
            op.return_value.open.return_value=io.BytesIO(self.wav)
            p.cloud(self.out,self.lines[:1],selected)
            req=op.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url,"https://speech.example.invalid/v1/audio/speech")
            self.assertEqual(json.loads(req.data)["model"],"custom")
            self.assertIn("speech.example.invalid",ask.call_args.args[1])
            for host in ["localhost","127.0.0.1","a.example/path","user@service.example"]:
                with patch.dict(os.environ,{"PRESENTER_COMPATIBLE_DEMO_HOST":host}):
                    with self.assertRaises(ValueError):p.validate(profile)
            with self.assertRaises(ValueError):
                voices.request_audio("Compatible","안내","calm","one",env=key,model="custom",host="changed.example")
            op.return_value.open.assert_called_once()
