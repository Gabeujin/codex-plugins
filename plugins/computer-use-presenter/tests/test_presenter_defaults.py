import sys,unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
import story,prefs,moderation,record

class Defaults(unittest.TestCase):
    def test_speed(self):
        self.assertEqual(prefs.DEFAULTS["speed"],1.12)
        self.assertEqual(prefs.PRESETS["guide"]["speed"],1.12)
    def test_focus(self):
        with patch.object(record,"step") as step:
            record.box(None,599,139,708,60,"search")
            step.assert_called_once_with(None,953,169,708,60,"search")
        for x in (-1,0,9,91,100):
            with self.assertRaises(ValueError):record.validate_box(dict(x=x,y=50,width=20,height=12),100,100)
    def test_vtt(self):
        with tempfile.TemporaryDirectory() as d:
            story.soundtrack(Path(d),[dict(step=1)]*60,[dict(text="A < B & C",options={"narration":False})])
            self.assertIn("A &lt; B &amp; C",(Path(d)/"guide.vtt").read_text("utf8"))
    def test_review_required(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):moderation.load(Path(d)/"take","key",[])
        for bad in (False,1,None):
            with self.assertRaises(ValueError):moderation.compile_plan(None,dict(reviewed=bad,source="key",regions=[]),"key",1,128,64)
    def plan(self,root,**kwargs):
        item=dict(first=1,last=2,rect=[8,8,150,50])
        item.update(kwargs)
        return moderation.compile_plan(root,dict(reviewed=True,source="key",regions=[item]),"key",4,180,80)
    def test_invalid(self):
        for params in (dict(first=-1),dict(last=4),dict(rect=[0,0,181,80]),dict(mode="image",asset="../x.png"),dict(mode="none")):
            with self.assertRaises(ValueError):self.plan(None,**params)
    def test_masks(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"branding").mkdir()
            Image.new("RGBA",(50,50),(255,0,0,0)).save(root/"branding/a.png")
            for opt in ({},dict(mode="text",text="브랜드"),dict(mode="image",asset="a.png")):
                regions=self.plan(root,**opt)
                for i in range(4):
                    raw=np.random.default_rng(1).integers(0,256,(80,180,3),dtype=np.uint8)
                    result=raw.copy()
                    moderation.apply(result,i,regions)
                    self.assertEqual(np.array_equal(raw,result),i not in (1,2))
                    self.assertTrue(np.array_equal(raw[:8],result[:8]))
