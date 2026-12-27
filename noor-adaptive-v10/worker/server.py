"""Private Noor reference-conditioned speech worker. No paid APIs or public listener."""
import argparse, hashlib, hmac, io, json, math, os, re, secrets, threading, wave
from array import array
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REFERENCE_SHA = "3417152b03472d4c075bfb7f4f3c375085d90ac3191a18c094e2ea80e4499c82"
ORIGIN = "https://dubaii.studio"
MAX_BODY = 20000
MAX_TEXT = 1800
RATE = 24000
MODEL_NAME = "ChatterboxMultilingualTTS"
VOICE_PROFILE = "noor-conversation-v11"
def split_text(text, limit=160):
    """Split only at whitespace; retain every written token, number and punctuation."""
    words = text.split()
    chunks, chunk = [], []
    for w in words:
        if len(w)>limit: raise ValueError("A single word is too long")
        if chunk and len(" ".join(chunk+[w])) > limit:
            chunks.append(" ".join(chunk)); chunk=[]
        chunk.append(w)
        if len(" ".join(chunk)) >= 50 and w.endswith((".", "؟", "!", "؛")) and not re.search(r"\d\.$",w):
            chunks.append(" ".join(chunk)); chunk=[]
    if chunk: chunks.append(" ".join(chunk))
    assert " ".join(chunks) == " ".join(words)
    return chunks

def wav_bytes(samples, rate):
    out = io.BytesIO()
    with wave.open(out,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate)
        w.writeframes(array("h", (round(max(-1,min(1,x))*32767) for x in samples)).tobytes())
    return out.getvalue()

def checked_reference(path):
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=REFERENCE_SHA:
        raise RuntimeError("The exact authorized reference WAV is missing or changed")
    return str(path)

class Voice:
    def __init__(self, reference, device="auto", threads=2):
        self.reference = checked_reference(reference)
        self.device = device
        self.threads = threads
        self.model = None
        self.busy = threading.Lock()
        self.state = "starting"
        self.error = None
    def load(self):
        try:
            import torch
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS
            torch.set_num_threads(self.threads)
            if self.device=="auto": self.device="cuda" if torch.cuda.is_available() else "cpu"
            self.model=ChatterboxMultilingualTTS.from_pretrained(device=self.device)
            if self.model.sr!=RATE: raise RuntimeError("Unexpected model sampling rate")
            self.state="ready"
        except Exception as exc:
            self.state="error";self.error=str(exc)
            print("Model load error:",self.error,flush=True)
    def synthesize(self,text):
        if self.state!="ready":raise RuntimeError("Reference voice model is not ready")
        import torch
        samples=[]
        # Reference conditioning is required on every chunk. Never use the built-in speaker.
        with torch.inference_mode():
            for chunk in split_text(text):
                result=self.model.generate(chunk,language_id="ar",audio_prompt_path=self.reference,
                     exaggeration=.45,cfg_weight=.4,temperature=.65)
                pcm=result.detach().to("cpu").float().reshape(-1).tolist()
                if not pcm or any(not math.isfinite(x) for x in pcm) or max(map(abs,pcm))<.005:
                    raise RuntimeError("Empty or invalid speech chunk")
                if len(pcm)/RATE < max(.4,len(chunk.split())/5.0):
                    raise RuntimeError("Speech chunk may be incomplete")
                if samples: samples.extend([0.0]*int(RATE*.18))
                samples.extend(pcm)
                if len(samples)>RATE*60:raise ValueError("Result exceeds sixty seconds; shorten or split the ad")
        return wav_bytes(samples,RATE)

def make_handler(voice,token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,fmt,*args):
            # No script text, reference, or token in logs.
            print("[noor]",self.command,self.path.split("?")[0],flush=True)
        def cors(self):
            self.send_header("Access-Control-Allow-Origin",ORIGIN)
            self.send_header("Vary","Origin")
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
        def respond(self,code,data,kind="application/json",extra=None):
            body=json.dumps(data,ensure_ascii=False).encode() if kind=="application/json" else data
            self.send_response(code);self.cors();self.send_header("Content-Type",kind)
            self.send_header("Content-Length",str(len(body)))
            if extra:
                for key,value in extra.items():self.send_header(key,value)
            self.end_headers();self.wfile.write(body)
        def allowed(self,auth=True):
            # Host validation blocks DNS rebinding. No remote/browser origins other than Dubai Studio.
            if self.headers.get("Host") not in ("127.0.0.1:8765","localhost:8765"):return False
            if self.headers.get("Origin")!=ORIGIN:return False
            return not auth or hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+token)
        def do_OPTIONS(self):
            if not self.allowed(False):self.respond(403,{"error":"Origin denied"});return
            self.send_response(204);self.cors()
            self.send_header("Access-Control-Allow-Methods","GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers","Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Private-Network","true")
            self.send_header("Access-Control-Max-Age","600");self.end_headers()
        def do_GET(self):
            if not self.allowed(): self.respond(403,{"error":"Unauthorized"});return
            if self.path!="/v1/health": self.respond(404,{"error":"Not found"});return
            self.respond(200,{"state":voice.state,"model":MODEL_NAME,"reference_sha256":REFERENCE_SHA,
                               "voice_profile":VOICE_PROFILE,"language":"ar","device":voice.device,"busy":voice.busy.locked()})
        def do_POST(self):
            if not self.allowed():self.respond(403,{"error":"Unauthorized"});return
            if self.path!="/v1/synthesize":self.respond(404,{"error":"Not found"});return
            if self.headers.get("Content-Type","").split(";")[0]!="application/json":
                self.respond(415,{"error":"JSON required"});return
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=MAX_BODY: raise ValueError("Invalid body length")
                data=json.loads(self.rfile.read(n))
                if not isinstance(data,dict) or data.get("reference_sha256")!=REFERENCE_SHA:
                    raise ValueError("Reference mismatch")
                text=data.get("text")
                if not isinstance(text,str) or not text.strip() or len(text)>MAX_TEXT:raise ValueError("Invalid text length")
                if not re.search(r"[\u0600-\u06ff]",text):raise ValueError("Arabic text required")
                split_text(text)
            except Exception:
                self.respond(400,{"error":"Invalid text or reference"});return
            if voice.state!="ready":self.respond(503,{"error":"Model is not ready"});return
            if not voice.busy.acquire(blocking=False):self.respond(409,{"error":"Already synthesizing"});return
            try:
                wav=voice.synthesize(text)
                self.respond(200,wav,"audio/wav",{"Access-Control-Expose-Headers":"X-Noor-Reference, X-Noor-Text-Sha256","X-Noor-Reference":REFERENCE_SHA,"X-Noor-Text-Sha256":hashlib.sha256(text.encode()).hexdigest()})
            except Exception as exc:
                print("Speech generation failed:",type(exc).__name__,flush=True)
                try:self.respond(500,{"error":"Reference synthesis failed"})
                except (BrokenPipeError, ConnectionResetError):pass
            finally:voice.busy.release()
    return Handler

def main():
    p=argparse.ArgumentParser();p.add_argument("--reference",type=Path,default=ROOT/"reference.wav")
    p.add_argument("--device",choices=["auto","cuda","cpu"],default="auto");p.add_argument("--threads",type=int,default=2)
    args=p.parse_args()
    voice=Voice(args.reference,args.device,max(1,min(args.threads,4)))
    config=ROOT/"local-token.txt"
    if not config.exists():
        with os.fdopen(os.open(config,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"w") as f:f.write(secrets.token_urlsafe(36))
    token=config.read_text().strip()
    if len(token)<32:raise RuntimeError("Invalid local token")
    print("Local pairing code (keep private):",token,flush=True)
    print("Noor worker listening on http://127.0.0.1:8765; loading model",flush=True)
    server=ThreadingHTTPServer(("127.0.0.1",8765),make_handler(voice,token))
    threading.Thread(target=voice.load,daemon=True).start()
    server.serve_forever()

if __name__=="__main__":main()
