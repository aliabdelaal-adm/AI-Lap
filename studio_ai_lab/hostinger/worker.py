"""Pull-only worker for a user-owned Dubai Studio PHP queue. No paid inference."""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
import requests

def work(url: str, token_file: Path, assets: dict[str, Path], *, once: bool=False):
    token = token_file.read_text().strip()
    if len(token)<32 or not url.startswith("https://dubaii.studio/"):
        raise ValueError("Worker must target the owner's HTTPS Dubai Studio URL")
    headers={"X-Noor-Worker":token}
    stop=threading.Event()
    def call(action,**kwargs):
        r=requests.post(url,params={"action":action},headers=headers,timeout=kwargs.pop("timeout",30),**kwargs)
        r.raise_for_status();return r.json()
    def heartbeat():
        while not stop.is_set():
            try: call("worker-heartbeat")
            except requests.RequestException: pass
            stop.wait(20)
    t=threading.Thread(target=heartbeat,daemon=True);t.start()
    try:
        while True:
            job=call("worker-claim").get("job")
            if not job:
                time.sleep(3);continue
            id=job["id"];ext=job["ext"]
            if ext not in {"jpg","png","webp"} or not __import__("re").fullmatch(r"[0-9a-f]{32}",id):raise ValueError("Invalid queue response")
            with tempfile.TemporaryDirectory(prefix="noor-cinematic-") as name:
                folder=Path(name);image=folder/("source."+ext);out=folder/"output"
                try:
                    r=requests.get(url,params={"action":"worker-input","id":id},headers=headers,timeout=60,stream=True);r.raise_for_status()
                    total=0
                    with image.open("wb") as f:
                        for chunk in r.iter_content(65536):
                            total+=len(chunk)
                            if total>12*1024*1024:raise ValueError("Image exceeds queue limit")
                            f.write(chunk)
                    args=[str(assets["python"]),"-m","studio_ai_lab.cinematic_auto","--image",str(image),"--output-dir",str(out)]
                    for option in ("a3s","depth","tessdata","asr"):args+=["--"+option,str(assets[option])]
                    # No provider credentials passed to inference children.
                    env={k:v for k,v in os.environ.items() if k in {"PATH","HOME","LANG","LC_ALL","LD_LIBRARY_PATH","TMPDIR"}}
                    env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1")
                    subprocess.run(args,env=env,check=True,timeout=2400)
                    report=json.loads((out/"report.json").read_text())
                    if report["speech_quality"]["automatic_gate_passed"]:
                        with (out/"preview.mp4").open("rb") as video:
                            call("worker-result",data={"id":id,"report":json.dumps(report,ensure_ascii=False)},files={"video":("preview.mp4",video,"video/mp4")},timeout=120)
                    else: call("worker-fail",data={"id":id,"report":json.dumps(report,ensure_ascii=False)})
                except Exception:
                    try: call("worker-fail",data={"id":id,"report":"{}"})
                    except Exception: pass
                    raise
            if once: break
    finally: stop.set();t.join(2)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--url",default="https://dubaii.studio/noor-cinematic.php")
    p.add_argument("--token-file",required=True,type=Path)
    for k in ("python","a3s","depth","tessdata","asr"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--once",action="store_true")
    a=p.parse_args()
    work(a.url,a.token_file,{k:getattr(a,k).resolve() for k in ("python","a3s","depth","tessdata","asr")},once=a.once)
if __name__=="__main__":main()
