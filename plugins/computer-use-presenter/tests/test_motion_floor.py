from pathlib import Path
import sys, unittest
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
import story,prefs

class Floor(unittest.TestCase):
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
