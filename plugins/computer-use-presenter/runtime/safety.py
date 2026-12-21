"""Local checks only. Findings never contain the matched text."""
import re,unicodedata

RULES={
 "email":r"[\w.+-]+\s*@\s*[\w.-]+\s*\.\s*\w+",
 "contact":r"(?<!\d)(?:\+?82[\s().-]*0?|0)(?:1[016789]|2|[3-6]\d|70)[\s().-]*\d{3,4}[\s.-]*\d{4}(?!\d)",
 "identifier":r"(?<!\d)(?:\d[ .-]*){9,19}(?!\d)|\d{3}-\d{2}-\d{5}",
 "secret":r"password|passcode|비밀\s*번호|인증\s*번호|접근\s*토큰|api[\s_-]*key|bearer\s+\S+|sk-[\w-]{10,}|AIza[\w-]{15,}|gh[pousr]_[\w]{12,}|private key",
 "path":r"https?://|www\.|[a-z]:[\\/]|\\\\[^\\]+\\|/(?:home|users)/",
 "personal":r"(?:담당자\s*이름|성명|주민번호|연락처|계좌번호|고객명|수취인|주소)\s*(?:[=:：]|에\s*\S+|은\s*\S+|는\s*\S+)|[가-힣]{2,4}\s*님"
}
def check(lines):
    findings=[]
    for n,line in enumerate(lines,1):
        clean="".join(c for c in unicodedata.normalize("NFKC",line) if unicodedata.category(c)!="Cf")
        for key,pattern in RULES.items():
            if re.search(pattern,clean,re.I):findings.append((n,key))
    return findings

def guard(lines):
    if not lines or any(type(t)!=str or not t.strip() or len(t)>500 for t in lines):
        raise ValueError("Invalid script")
    if check(lines) or check(["".join(lines)]):raise ValueError("Sensitive script blocked")
