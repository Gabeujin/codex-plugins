from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
import story,prefs

class DirectionTests(unittest.TestCase):
    def plan(self,**options):
        s=dict(t=1000,kind="step",text="파일 첨부",x=470,y=335,width=55,height=30,context="form",meaning="upload")
        data=[dict(t=0,bounds=[0,0,800,500],kind="start"),s,dict(kind="end",t=12000)]
        m=dict(click=2100,input=8000,input_times=[3300,7600,8000],result="접수 완료",evidence="visible",observed=9000)
        ss=story.scenes(data,[m])
        ss[0]["options"]=dict(prefs.DEFAULTS,**options)
        return story.base_plan(ss,[dict(t=t) for t in (500,2200,3310,7610,8010)],data)
    def test_click_and_retreat(self):
        rows=self.plan()
        i=next(i for i,r in enumerate(rows) if r["event"]=="click")
        self.assertEqual(rows[i]["cursor"],[470,335])
        self.assertGreater(rows[i+60]["cursor"][0],490)
        self.assertEqual(rows[i+25]["image"],0)
        self.assertTrue(all(a["source"]<=b["source"] for a,b in zip(rows,rows[1:])))
    def test_character(self):
        rows=self.plan()
        for i in (2,3,4):
            self.assertGreaterEqual(sum(r["image"]==i for r in rows),32)
    def test_no_cursor(self):
        self.assertFalse(any("cursor" in r for r in self.plan(pointer="none")))
    def test_steady(self):
        rows=self.plan(motion="steady")
        self.assertTrue(all(r["camera"]==[1,0,0] for r in rows))
        self.assertEqual({tuple(r["cursor"]) for r in rows if "cursor" in r},{(470,335)})
    def test_confirmation(self):
        for s in ("처리 중","접수 실패","완료 예정","제출 완료 여부 미확인","서버 오류"):
            self.assertFalse(story.completed(s))
        self.assertTrue(story.completed("저장 완료"))
    def test_cut(self):
        with self.assertRaisesRegex(ValueError,"pre-click"):
            story.base_plan([dict(click=100)],[dict(t=110)],[])
    def test_pacing(self):
        self.assertEqual([story.direction(dict(text=t)) for t in ("파일 첨부","신청 확정","옵션 선택","메뉴 열기")],["document","decision","choice","move"])
