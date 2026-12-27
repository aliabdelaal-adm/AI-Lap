import hashlib, http.client, json, sys, threading, unittest, wave, io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"worker"))
from server import *
TOKEN="test-only-"+"x"*36
class FakeVoice:
    # Test fixture only; never used by production.
    state="ready";device="test";busy=threading.Lock()
    def synthesize(self,text):
        self.last=text
        return wav_bytes([.1,-.1]*12000,RATE)
class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.voice=FakeVoice()
        cls.s=ThreadingHTTPServer(("127.0.0.1",0),make_handler(cls.voice,TOKEN))
        cls.t=threading.Thread(target=cls.s.serve_forever,daemon=True);cls.t.start()
    @classmethod
    def tearDownClass(cls):cls.s.shutdown();cls.s.server_close()
    def call(self,method,path,body=None,origin=ORIGIN,token=TOKEN,host="127.0.0.1:8765"):
        c=http.client.HTTPConnection("127.0.0.1",self.s.server_port,timeout=3)
        headers={"Host":host,"Origin":origin,"Authorization":"Bearer "+token,"Content-Type":"application/json"}
        c.request(method,path,body=json.dumps(body,ensure_ascii=False).encode() if body else None,headers=headers)
        r=c.getresponse();result=(r.status,dict(r.getheaders()),r.read());c.close();return result
    def test_exact_tokens(self):
        t="مالح فاخر من الآخر. السعر ٩٠٫٥ درهم! خصم ٢٥٪. اطلب الآن من maleh.vip. "*20
        self.assertEqual(" ".join(split_text(t))," ".join(t.split()))
    def test_auth_and_origin(self):
        code,_,body=self.call("GET","/v1/health")
        self.assertEqual(code,200); self.assertEqual(json.loads(body)["voice_profile"],"noor-conversation-v11")
        self.assertEqual(self.call("GET","/v1/health",origin="https://outside.example")[0],403)
        self.assertEqual(self.call("GET","/v1/health",token="wrong")[0],403)
        self.assertEqual(self.call("GET","/v1/health",host="outside.example")[0],403)
    def test_reference_and_each_new_text(self):
        one="مالح فاخر. السعر ٩٠ درهم."
        two="الحبول من فاخر. السعر ١٢٠ درهم."
        for text in (one,two):
            code,headers,data=self.call("POST","/v1/synthesize",{"text":text,"reference_sha256":REFERENCE_SHA})
            self.assertEqual(code,200);self.assertEqual(self.voice.last,text)
            self.assertEqual(headers["X-Noor-Text-Sha256"],hashlib.sha256(text.encode()).hexdigest())
            self.assertEqual(headers["X-Noor-Reference"],REFERENCE_SHA)
            with wave.open(io.BytesIO(data)) as w:self.assertEqual(w.getframerate(),RATE)
        self.assertEqual(self.call("POST","/v1/synthesize",{"text":two,"reference_sha256":"incorrect"})[0],400)
        self.assertEqual(self.call("POST","/v1/synthesize",{"text":two,"reference_sha256":"79df5dd8f55a403e758e33b13ed1dd44acae43661959c19c46e1b4d33a84371e"})[0],400)
    def test_unavailable_no_fallback(self):
        self.voice.state="error"
        try:self.assertEqual(self.call("POST","/v1/synthesize",{"text":"إعلان جديد","reference_sha256":REFERENCE_SHA})[0],503)
        finally:self.voice.state="ready"
    def test_preflight(self):
        self.assertEqual(self.call("OPTIONS","/v1/synthesize")[0],204)
        self.assertEqual(self.call("OPTIONS","/v1/synthesize",origin="https://other.example")[0],403)
    def test_reference_file(self):
        ref=Path(__file__).resolve().parents[1]/"worker"/"reference.wav"
        if ref.exists():self.assertEqual(checked_reference(ref),str(ref))
        with self.assertRaises(RuntimeError):checked_reference(Path("missing-voice.wav"))
if __name__=="__main__":unittest.main()
