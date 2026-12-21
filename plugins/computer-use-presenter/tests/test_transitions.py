import sys, unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
import transitions,moderation


class ScrollTests(unittest.TestCase):
    def test_vertical(self):
        page=np.random.default_rng(5).integers(0,256,(550,500),dtype=np.uint8)
        def view(pos):
            a=page[pos:pos+400].copy()
            a[:80]=50
            a[:,445:]=30
            return a
        for start,end in [(0,100),(100,0)]:
            a,b=view(start),view(end)
            self.assertEqual(transitions.displacement(a,b),end-start)
            rows=[{} for _ in range(80)]
            transitions.interpolate(rows,80,[(0,0),(end-start,1)])
            for row in rows:
                scroll=row["scroll"]
                np.testing.assert_array_equal(transitions.translate(a,b,scroll),view(start+scroll[2]))

    def test_new_mask_on_revision(self):
        rows=[dict(step=1,image=3,scroll=[10,6,2,10]),
              dict(step=1,image=6,scroll=[10,7,9,10]),
              dict(step=2,image=8,scroll=[10,9,1,10])]
        transitions.exclude_masked(rows,[(4,5,0,0,40,40,None,None)])
        self.assertEqual([r["image"] for r in rows],[3,7,8])
        self.assertEqual(["scroll" in r for r in rows],[False,False,True])

    def test_cut(self):
        rng=np.random.default_rng(7)
        self.assertIsNone(transitions.displacement(*rng.integers(0,256,(2,400,500),dtype=np.uint8)))

    def test_mask_edges(self):
        raw=np.random.default_rng(3).integers(0,256,(160,160,3),dtype=np.uint8)
        for i in range(4):
            a=raw.copy()
            moderation.apply(a,i,[(1,2,10,10,130,130,None,None)])
            self.assertEqual(np.array_equal(raw,a),i in (0,3))
            np.testing.assert_array_equal(a[:10],raw[:10])
