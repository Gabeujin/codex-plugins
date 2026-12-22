from pathlib import Path
import sys, unittest
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
import story,prefs

class Floor(unittest.TestCase):
    def test_path_limits(self):
        for w,h in ((1920,1080),(720,1280)):
            for x,y in ((.2,.5),(.8,.5),(.5,.2),(.5,.8)):
                camera=[1.6,.6*w if x<.5 else 0,.6*h if y<.5 else 0]
                r=dict(camera=camera,cursor=[x*w,y*h],cursorSize=2,step=1)
                story.fit_path([r],w,h)
                z,a,b=r["camera"]
                self.assertTrue(1<z<1.6)
                u,v=x*w*z-a,y*h*z-b
                self.assertGreaterEqual(min(u,v,w-u,h-v)+1e-6,120*min(w,h)/1080)

    def test_zoom_recovery(self):
        rows=[dict(camera=[1.5,960,0],step=1) for _ in range(61)]
        rows[30]["cursor"]=[20,400]
        self.assertIn([30,"offscreen"],story.inspect_frames(rows,[dict(id=1)],1920,1080)["issues"])
        story.fit_path(rows,1920,1080)
        zoom=[r["camera"][0] for r in rows]
        self.assertEqual(zoom[30],1)
        self.assertEqual(zoom[0],1.5)
        self.assertEqual(zoom,zoom[::-1])
        self.assertLess(max(abs(a-b) for a,b in zip(zoom,zoom[1:])),.04)
        self.assertEqual(rows[30]["cursor"],[20,400])

    def test_margin_gate(self):
        r=dict(step=1,camera=[1.5,960,0],cursor=[680,400],event="click")
        ss=[dict(id=1,x=680,y=400)]
        self.assertEqual(story.inspect_frames([r],ss,1920,1080)["issues"],[[0,"cursor margin"]])
        story.fit_path([r],1920,1080)
        self.assertEqual(story.inspect_frames([r],ss,1920,1080)["issues"],[])

    def test_defaults(self):
        for key,value in dict(labels=False,narration=True,pointer="ripple",motion="smooth").items():
            self.assertEqual(prefs.DEFAULTS[key],value)

    def test_response(self):
        a=np.zeros((120,120),np.uint8)
        with patch.object(story.cv,"imread",side_effect=[a,a,a,255-a]):
            self.assertFalse(story.visible_change(Path("."),[1,2,3]))
            self.assertTrue(story.visible_change(Path("."),[1,2,3]))
        self.assertFalse(story.visible_change(Path("."),[1]))

    def test_click_without_pointer(self):
        report={"issues":[]}
        rows=[dict(step=1,phase="press",event="click",image=1)]
        story.check_motion(report,rows,[dict(id=1,options=prefs.DEFAULTS)],Path("."))
        self.assertIn([1,"missing pointer"],report["issues"])
        self.assertIn([1,"no visible response"],report["issues"])

    def test_narration(self):
        rows=[dict(step=1,phase=x) for x in ("press","result","outro")]
        cues=story.captions(rows,[dict(text="선택",result="신청 안내")])
        self.assertEqual([c["text"] for c in cues if c["voice"]],["선택","신청 안내"])

    def test_silence(self):
        with patch.object(story.cv,"VideoCapture") as cam,patch.object(story.subprocess,"check_output",return_value=bytes(44100)):
            cam.return_value.get.side_effect=[1920,1080,60,60]
            with self.assertRaisesRegex(ValueError,"Missing speech"):
                story.verify_output(Path("."),[dict(step=1)]*60,[dict(text="선택")])
