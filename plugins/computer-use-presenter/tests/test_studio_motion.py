import sys,unittest,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
import story,prefs

class StudioMotion(unittest.TestCase):
    def test_classification(self):
        for text,context,expected in [("확인","서버 오류","error"),("다음","주의","warning"),("승인","신청","approval"),("선택","전자 서류함","document")]:
            self.assertEqual(story.semantic(dict(text=text,context=context)),expected)
    def test_limits(self):
        for key,value in [('travel',0),('curve',.55),('cursorSize',2),('narration',1)]:
            with self.assertRaises(ValueError):prefs.valid(dict(prefs.DEFAULTS,**{key:value}))
    def test_layout(self):
        s=dict(id=1,width=160,height=45,text="선택 후 상태 확인",x=420,y=290,options=dict(prefs.DEFAULTS,labels=True))
        rows=[dict(step=1,local=j,camera=[1.1,20,15],cursor=[420,420-j],phase='guide',event='click' if j==96 else '') for j in range(120)]
        story.layout(rows,[s],900,500)
        self.assertTrue(all("tip" in r for r in rows))
        self.assertEqual(len(set(tuple(r["tip"]) for r in rows)),1)
    def test_negative_quality(self):
        s=dict(id=1,x=10,y=10,inputs=[dict(t=50)])
        row=dict(step=1,phase="guide",cursor=[100,100],camera=[1,0,0],tip=[95,95,130,130])
        errors=story.inspect_frames([row],[s],2332,1080)["issues"]
        self.assertEqual({e[1] for e in errors},{"missing click","missing input frame","overlap"})
    def test_caption(self):
        with tempfile.TemporaryDirectory() as d:
            rows=[dict(step=1) for _ in range(60)]+[dict(step=1,ending=j) for j in range(156)]
            story.soundtrack(Path(d),rows,[dict(text="다음 단계",options=dict(narration=False))])
            text=(Path(d)/'guide.srt').read_text("utf-8-sig")
            self.assertIn("00:00:01,000",text)
            self.assertIn("다음 단계",text)
            self.assertFalse((Path(d)/"narrated.mp4").exists())
