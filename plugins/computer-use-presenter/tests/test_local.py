"""Offline checks. Run with python -B tests/test_local.py."""
import sys, os, unittest, tempfile, pathlib, json
from unittest.mock import patch
sys.dont_write_bytecode=True
Path=pathlib.Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"runtime"))
import server,prefs,story,studio

class Test(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        env=patch.dict(os.environ,LOCALAPPDATA=self.directory.name)
        env.start()
        self.addCleanup(env.stop)
    def test_content_rejected(self):
        for item in [{"work":"private"},{"zoom":True},{"style":"Document"},{"speed":float("inf")},{"labels":1}]:
            with self.assertRaises((KeyError,ValueError)):prefs.save({**prefs.DEFAULTS,**item})
        with self.assertRaises(ValueError):prefs.parse('{"speed":1,"speed":2}')
        self.assertFalse(prefs.path().exists())
    def test_preferences(self):
        for p in prefs.PRESETS.values():
            prefs.save(p)
            self.assertEqual(prefs.current(),p)
        with patch("os.replace",side_effect=OSError):
            with self.assertRaises(OSError):prefs.save(prefs.DEFAULTS)
        self.assertEqual(prefs.current(),prefs.PRESETS["intro"])
    def test_protocol(self):
        with patch.object(server,"send") as send:
            server.start(1,{"capabilities":{"elicitation":{"url":{}}}})
            server.ask(2,prefs.DEFAULTS)
            self.assertEqual(send.call_args.kwargs["result"]["structuredContent"]["status"],"needs_form")
            server.start(3,{"capabilities":{"elicitation":{"form":{}}}})
            for action in ("cancel","decline","accept"):
                server.ask(4,prefs.PRESETS["ojt"])
                msg=send.call_args.kwargs
                self.assertEqual(msg["method"],"elicitation/create")
                server.answer(msg["id"],{"result":{"action":action,"content":prefs.PRESETS["ojt"]}})
                self.assertEqual(prefs.path().exists(),action=="accept")
    def test_storage(self):
        for key in ("../test","file:name","C:/root","a"*33):
            with self.assertRaises(ValueError):studio.job(key)
        with self.assertRaises(ValueError):prefs.external(root/"out.mp4")
        self.assertEqual({t["name"] for t in server.tools()},
            {"presenter_finish","presenter_apply","presenter_panel","presenter_defaults","presenter_plan","presenter_guide"})
    def test_timing(self):
        for p in prefs.PRESETS.values():
            s=dict(id=1,t=0,click=1500,input=2000,observed=2900,until=5000,
                   width=240,height=60,x=250,y=400,options=p)
            rows=story.base_plan([s],[{"t":0}],[{"t":0,"bounds":[0,0,500,900]},{"t":5000}])
            self.assertEqual([r["event"] for r in rows if r["event"]],["click","input"])
            self.assertTrue(all(.9999<=r["camera"][0]<=p["zoom"]+.0001 for r in rows))
            edited=story.timeline(rows,[dict(at=1,seconds=3,text="Hold")],500,900)
            self.assertEqual(len(edited),len(rows)+180)
            self.assertEqual(len({r["source"] for r in edited[60:240]}),1)
    def test_cancel_is_final(self):
        folder=Path(self.directory.name)
        take=folder/"take"
        take.mkdir()
        (take/"timeline.jsonl").write_text(json.dumps(dict(kind="end",status="completed")))
        studio.seal(take,True)
        with self.assertRaises(ValueError):studio.seal(take)
        with self.assertRaises(ValueError):studio.render(folder,dict(options=prefs.DEFAULTS))

    def test_stale(self):
        old=prefs.current()
        prefs.save(prefs.PRESETS["ojt"],old)
        with self.assertRaises(prefs.Conflict):prefs.save(prefs.PRESETS["release"],old)
        self.assertEqual(prefs.current(),prefs.PRESETS["ojt"])

    def test_fixed_between_moving_steps(self):
        ss=[dict(id=i+1,t=i*5000,click=i*5000+1000,observed=i*5000+3000,until=(i+1)*5000,
                 width=180,height=56,x=180,y=680,options=dict(prefs.DEFAULTS,motion=m))
            for i,m in enumerate(("smooth","steady","cinematic"))]
        rows=story.base_plan(ss,[dict(t=0)],[dict(bounds=[0,0,450,800]),dict(t=15000)])
        fixed=[r["camera"] for r in rows if r["step"]==2]
        self.assertTrue(fixed and all(c==[1,0,0] for c in fixed))

    def test_text_fit(self):
        with self.assertRaises(ValueError):
            story.preflight([dict(note=dict(text="X\n"*20),elapsed=0)],1920,1080)

    def test_record_consent(self):
        import record
        from unittest.mock import Mock
        take=Path(self.directory.name)/"take"
        cam=Mock(h=1,name="demo",owner=2,rect=(0,0,100,100))
        cam.name="demo"
        with patch.object(record,"overlay"),patch.object(record,"Camera",return_value=cam),patch.object(record,"loop") as loop,patch("dialogs.prompt") as ask:
            for decision in ("decline","timeout","cancel","error"):
                ask.return_value=(decision,None)
                record.record(take,"demo")
                self.assertFalse(take.exists())
                loop.assert_not_called()
            ask.return_value=("yes",None)
            with patch.object(record,"u") as user,patch.object(record,"pid",return_value=2),patch.object(record,"title",return_value="demo"),patch.object(record,"bounds",return_value=cam.rect):
                user.IsIconic.return_value=False
                user.IsWindowVisible.return_value=True
                user.IsZoomed.return_value=False
                with self.assertRaises(RuntimeError):record.record(take,"demo")
                user.IsZoomed.return_value=True
                record.record(take,"demo")
                loop.assert_called_once()

    def test_local_finish(self):
        with patch("dialogs.prompt") as ask,patch.object(studio,"render") as render:
            for i,action in enumerate(("decline","cancel","error","timeout","accept")):
                folder=Path(self.directory.name)/str(i)
                folder.mkdir()
                ask.return_value=(action,prefs.PRESETS["release"])
                studio.finish_local(folder,"ojt")
                if i<3:render.assert_not_called()
                if action=="timeout":
                    render.assert_called_once_with(folder,dict(options=prefs.PRESETS["ojt"]))
                    self.assertFalse(prefs.path().exists())
                if action=="accept":self.assertEqual(prefs.current(),prefs.PRESETS["release"])
                with self.assertRaises(FileExistsError):studio.finish_local(folder)
            self.assertEqual(render.call_count,2)

    def test_host_decline(self):
        with patch.object(server,"form",True),patch.object(server,"send") as sent:
            server.ask(88,prefs.DEFAULTS)
            token=sent.call_args.kwargs["id"]
            server.answer(token,dict(result=dict(action="decline")))
            result=sent.call_args.kwargs["result"]["structuredContent"]
            self.assertEqual((result["status"],result["initiator"]),("decline","unknown"))
            self.assertFalse(prefs.path().exists())

    def test_stop_modes(self):
        with patch.object(studio,"seal"),patch.object(studio,"finish_local") as finish:
            folder=Path(self.directory.name)
            studio.capture("cancel",folder,[])
            studio.capture("stop",folder,["--mcp"])
            finish.assert_not_called()
            studio.capture("stop",folder,[])
            finish.assert_called_once_with(folder,None)

    def test_legacy_and_plan(self):
        p=prefs.path()
        p.parent.mkdir(parents=True,exist_ok=True)
        old={k:prefs.PRESETS["ojt"][k] for k in prefs.LEGACY}
        p.write_text(json.dumps(old))
        self.assertEqual(prefs.current()["speed"],.75)
        with patch.object(server,"send") as send:
            for control,expected in (("text","type_graphemes"),("select","click_option"),("radio","click_radio")):
                server.call(1,dict(name="presenter_plan",arguments=dict(control=control)))
                self.assertIn(expected,send.call_args.kwargs["result"]["structuredContent"]["plan"]["actions"])
        self.assertEqual(json.loads(p.read_text()),old)

    def test_graphic(self):
        rows=[dict(camera=[1,0,0]) for i in range(120)]
        clip=dict(kind="graphic",at=1,seconds=1,effect="orbit")
        story.timeline(rows,[clip],500,900)
        self.assertNotIn("graphic",rows[59])
        self.assertEqual(rows[119]["graphic"]["elapsed"],59)
        with self.assertRaises(ValueError):story.timeline(rows,[dict(clip,effect="unknown")],500,900)

    def test_input_duration(self):
        s=dict(id=1,t=0,click=1000,input=5000,observed=5800,until=6200)
        rows=story.sample(list(story.plan_step(s)),1)
        focus=[r for r in rows if r["phase"]=="focus"]
        self.assertEqual(len(focus),240)
        self.assertEqual(len(set(r["source"] for r in focus)),240)

    def test_camera(self):
        rows=[dict(camera=[1,0,0]) for i in range(120)]
        edit=dict(kind="camera",at=0,seconds=2,x=.5,y=.5,zoom=1.5)
        shot=story.timeline(rows,[edit],500,900)
        self.assertEqual(shot[60]["camera"],[1.5,125,225])
        self.assertEqual(shot[0]["camera"],shot[-1]["camera"])
        with self.assertRaises(ValueError):story.timeline(rows,[edit],500,900)

if __name__=="__main__":unittest.main(verbosity=2)
