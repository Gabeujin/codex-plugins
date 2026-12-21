import sys,tempfile,unittest,io,wave
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from spend import Batch
class Spend(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.batch=lambda:Batch(Path(temp.name)/"output","model","voice","calm",["하나","둘","둘"])
        buf=io.BytesIO()
        with wave.open(buf,"wb") as w:
            w.setparams((1,2,24000,0,"NONE",""))
            w.writeframes(bytes(4000))
        self.wav=buf.getvalue()
    def test_limits(self):
        b=self.batch()
        for limits in [(0,0,0),(1,10,1),(2,2,1),(2,10,0),(2,10,float("nan"))]:
            with self.assertRaises(ValueError):b.approve(*limits)
        with self.assertRaises(ValueError):b.render(self.fail)
    def test_success(self):
        b=self.batch()
        self.assertEqual(b.count,2)
        b.approve(2,3,1)
        self.assertEqual(len(b.render(lambda t:self.wav)),3)
        b=self.batch()
        b.approve()
        self.assertEqual(len(b.render(self.fail)),3)
    def test_ambiguous(self):
        b=self.batch()
        b.approve(2,3,1)
        def send(t):
            if t=="둘":raise TimeoutError()
            return self.wav
        with self.assertRaises(TimeoutError):b.render(send)
        with self.assertRaises(ValueError):self.batch()
    def test_sample_then_full(self):
        sample=Batch(self.batch().root.parent/"output","model","voice","calm",["하나"])
        sample.approve(1,2,1)
        sample.render(lambda t:self.wav)
        full=self.batch()
        self.assertEqual((full.count,full.chars),(1,1))
        full.approve(1,1,1)
        sent=[]
        full.render(lambda t:sent.append(t) or self.wav)
        self.assertEqual(sent,["둘"])
        self.assertEqual(Batch(full.root.parent/"out","model","other","calm",["하나"]).count,1)

    def test_mutation(self):
        for key in ("voice","model","style","lines"):
            b=self.batch()
            b.approve(2,3,1)
            setattr(b,key,"changed")
            with self.assertRaises(ValueError):b.render(self.fail)
    def test_concurrent(self):
        first,second=self.batch(),self.batch()
        for b in [first,second]:b.approve(2,3,1)
        first.render(lambda t:self.wav)
        with self.assertRaises(FileExistsError):second.render(self.fail)
