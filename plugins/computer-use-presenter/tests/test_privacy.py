import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
import voices,safety
class Privacy(unittest.TestCase):
    def test_stop_before_first(self):
        for sample in ("연락처: 010-" + "0000-0000","테스트＠example.invalid","123456-1234567","api\u200b_key=demo","담당자 이름에 홍길동을 입력합니다",r"C:\Example\demo"):
            with patch.object(voices,'request_audio') as req:
                with self.assertRaises(ValueError) as e:voices.prepare(None,['다음',sample],('Gemini','calm',None),None)
                req.assert_not_called()
                self.assertNotIn(sample,str(e.exception))
    def test_clean(self):
        safety.guard(["신청 내역을 확인하세요","연락처를 입력하세요"])
    def test_split(self):
        with self.assertRaises(ValueError):safety.guard(["test@","example.invalid"])
