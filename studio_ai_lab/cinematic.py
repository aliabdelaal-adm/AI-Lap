"""Offline depth-aware 2.5D ad photography, with text-safe framing.

This is a deterministic renderer using original pixels, not a diffusion video
model: it does not hallucinate new objects, manipulate a face or alter prices.
"""
from __future__ import annotations

import argparse
import math
import os
import subprocess
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

WIDTH, HEIGHT, FPS = 1080, 1920, 30

def load_photo(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        if not 0 < im.width * im.height <= 25_000_000:
            raise ValueError("Unsupported image dimensions")
        rgb = np.array(ImageOps.exif_transpose(im).convert("RGB"))
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

def estimate_depth(bgr: np.ndarray, local_model: Path) -> np.ndarray:
    """Depth Anything V2 Small ONNX; no download or external inference."""
    if not local_model.is_file():
        raise RuntimeError("Pinned offline depth model missing")
    h,w=bgr.shape[:2]
    # Limit compute and preserve aspect; ViT requires multiples of 14.
    long_side=518
    ih=max(14,round(h/max(h,w)*long_side/14)*14)
    iw=max(14,round(w/max(h,w)*long_side/14)*14)
    rgb=cv2.cvtColor(cv2.resize(bgr,(iw,ih),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB).astype(np.float32)/255
    x=((rgb-np.array([.485,.456,.406],dtype=np.float32))/np.array([.229,.224,.225],dtype=np.float32)).transpose(2,0,1)[None]
    opts=ort.SessionOptions(); opts.intra_op_num_threads=4; opts.inter_op_num_threads=1
    sess=ort.InferenceSession(str(local_model),sess_options=opts,providers=["CPUExecutionProvider"])
    pred=np.squeeze(sess.run(None,{sess.get_inputs()[0].name:np.ascontiguousarray(x)})[0])
    lo,hi=np.percentile(pred,[3,97])
    if not np.isfinite(pred).all() or hi-lo < 1e-6:
        raise RuntimeError("Depth model returned invalid or flat data")
    depth=np.clip((pred-lo)/(hi-lo),0,1).astype(np.float32)
    return cv2.resize(depth,(w,h),interpolation=cv2.INTER_CUBIC).clip(0,1)

def cover(im: np.ndarray,w:int,h:int) -> np.ndarray:
    s=max(w/im.shape[1],h/im.shape[0])
    ow,oh=math.ceil(im.shape[1]*s),math.ceil(im.shape[0]*s)
    r=cv2.resize(im,(ow,oh),interpolation=cv2.INTER_LINEAR)
    return r[(oh-h)//2:(oh-h)//2+h,(ow-w)//2:(ow-w)//2+w].copy()

def smooth(t: float) -> float:
    t=float(np.clip(t,0,1))
    return t*t*(3-2*t)

def shot_params(t: float) -> tuple[float,float,float]:
    """Full-art opening, detail dolly, full-art end card with eased transitions."""
    if t < .25:
        a=smooth(t/.25); return 1+.018*a,0.,0.
    if t < .69:
        a=smooth((t-.25)/.44)
        return 1.20+.06*a, .70+.30*a, 1.0
    a=smooth((t-.69)/.19)
    return 1.27-(.27*a),1-a,1-a

def depth_focus(depth: np.ndarray, protected: np.ndarray) -> tuple[float,float]:
    h,w=depth.shape
    yy,xx=np.mgrid[0:h,0:w]
    central=np.exp(-((xx/w-.5)**2/.13+(yy/h-.52)**2/.1))
    near=np.maximum(depth-.49,0)**2
    weights=near*central*(1-protected)
    total=float(weights.sum())
    if total < 1e-4: return w*.5,h*.5
    return float(np.clip((xx*weights).sum()/total,w*.3,w*.7)),float(np.clip((yy*weights).sum()/total,h*.35,h*.7))

def make_protection(shape, boxes) -> np.ndarray:
    h,w=shape; mask=np.zeros((h,w),np.float32)
    for (x,y,bw,bh) in boxes:
        x1,y1=max(0,int(x)-7),max(0,int(y)-7)
        x2,y2=min(w,int(x+bw)+7),min(h,int(y+bh)+7)
        if x2>x1 and y2>y1: mask[y1:y2,x1:x2]=1
    return cv2.GaussianBlur(mask,(0,0),4).clip(0,1)

def render_cinematic(image: Path, speech: Path, depth_model: Path, output: Path,
                     speech_duration: float, *, boxes=(), fps: int=FPS) -> dict:
    original=load_photo(image); h,w=original.shape[:2]
    depth=estimate_depth(original,depth_model)
    protected=make_protection((h,w),boxes)
    fx,fy=depth_focus(depth,protected)
    depth=cv2.GaussianBlur(depth,(0,0),6)
    # Interpret text-rich composition as a poster, not a photograph. Never crop
    # product offers/prices, even in the middle shot.
    poster=len(boxes)>=5
    # Full-art foreground, atmosphere derived from the very same original.
    scl=min((WIDTH-90)/w,(HEIGHT-300)/h)
    cw,ch=round(w*scl),round(h*scl)
    cw=max(2,cw);ch=max(2,ch)
    gxx,gyy=np.meshgrid(np.linspace(0,w-1,cw,dtype=np.float32),np.linspace(0,h-1,ch,dtype=np.float32))
    bg=cover(original,WIDTH,HEIGHT)
    bg=cv2.GaussianBlur(cv2.resize(bg,(270,480)),(0,0),18)
    bg=cv2.resize(bg,(WIDTH,HEIGHT),interpolation=cv2.INTER_CUBIC).astype(np.float32)
    yy,xx=np.mgrid[0:HEIGHT,0:WIDTH]
    vignette=(.63-.31*np.clip(((xx-WIDTH/2)/(WIDTH*.72))**2+((yy-HEIGHT/2)/(HEIGHT*.72))**2,0,1))[:,:,None]
    backdrop=np.clip(bg*vignette+np.array([8,5,3],dtype=np.float32),0,255).astype(np.uint8)
    del bg,xx,yy,vignette
    duration=max(4.,speech_duration+.95); total=math.ceil(duration*fps)
    output.parent.mkdir(parents=True,exist_ok=True)
    args=["ffmpeg","-hide_banner","-loglevel","error","-nostdin","-y","-threads","3",
          "-f","rawvideo","-pixel_format","bgr24","-video_size",f"{WIDTH}x{HEIGHT}","-framerate",str(fps),"-i","pipe:0",
          "-protocol_whitelist","file,pipe","-i",str(speech),"-map","0:v:0","-map","1:a:0",
          "-c:v","libx264","-preset","veryfast","-crf","19","-pix_fmt","yuv420p","-threads","3",
          "-af","highpass=f=70,alimiter=limit=0.89,adelay=180:all=1,apad","-c:a","aac","-b:a","160k",
          "-t",f"{total/fps:.4f}","-movflags","+faststart","-map_metadata","-1",str(output)]
    env={k:v for k,v in os.environ.items() if k in {"PATH","HOME","LANG","LC_ALL","LD_LIBRARY_PATH","TMPDIR"}}
    p=subprocess.Popen(args,stdin=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
    try:
        # Background remains stable; separate camera planes move by estimated depth.
        for frame in range(total):
            t=frame/max(1,total-1)
            zoom,focus,parallax=shot_params(t)
            cx=w/2+(fx-w/2)*focus; cy=h/2+(fy-h/2)*focus
            # Poster mode preserves every pixel of the source and creates the
            # push using the size of the entire card; no text is truncated.
            card_scale=1.
            if poster:
                card_scale=.91+.09*smooth(min(1,max(0,(zoom-1)/.20)))
                zoom=1.;cx=w/2;cy=h/2;parallax=0.
            cx=float(np.clip(cx,w/(2*zoom),w-w/(2*zoom)))
            cy=float(np.clip(cy,h/(2*zoom),h-h/(2*zoom)))
            mx=(gxx-w/2)/zoom+cx; my=(gyy-h/2)/zoom+cy
            d=cv2.remap(depth,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
            m=cv2.remap(protected,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
            # Text regions have zero differential displacement. Motion never invents pixels.
            sway=9*math.sin(2*math.pi*t)*parallax
            mx=mx+sway*(d-.5)*(1-m)
            my=my+2.5*math.sin(math.pi*t)*(d-.5)*(1-m)*parallax
            card=cv2.remap(original,mx.astype(np.float32),my.astype(np.float32),cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE)
            # Full card stays in a generous safe area, with restrained spotlight/shadow.
            canvas=backdrop.copy()
            fw,fh=max(2,round(cw*card_scale)),max(2,round(ch*card_scale))
            if (fw,fh)!=(cw,ch): card=cv2.resize(card,(fw,fh),interpolation=cv2.INTER_AREA)
            x=(WIDTH-fw)//2; y=(HEIGHT-fh)//2+int(18*math.sin(2*math.pi*t))
            if poster:
                # Gentle separate background movement, based on scene-depth
                # focus; keeps the offer, price and all typography in sharp focus.
                delta=round(12*math.sin(2*math.pi*t)*(fx/w-.5)*2)
                canvas=np.roll(canvas,delta,axis=1)
            cv2.rectangle(canvas,(x-3,y-3),(x+fw+3,y+fh+3),(40,43,48),-1)
            canvas[y:y+fh,x:x+fw]=card
            p.stdin.write(canvas.tobytes())
        p.stdin.close()
        err=p.stderr.read(); status=p.wait(timeout=120)
        if status: raise RuntimeError(err[-500:].decode(errors="replace"))
    except BaseException:
        p.kill();p.wait();output.unlink(missing_ok=True);raise
    return {"duration_seconds":round(total/fps,3),"width":WIDTH,"height":HEIGHT,"fps":fps,
            "visual_method":"three-shot original-image depth-aware 2.5D camera montage",
            "neural_video_generation":False,"depth_model":"Depth Anything V2 Small",
            "text_safe_opening_and_final":True,"all_text_artwork_preserved":poster,"focus":[round(fx/w,3),round(fy/h,3)],
            "protected_text_regions":len(boxes),"size_bytes":output.stat().st_size}

def main():
    p=argparse.ArgumentParser()
    for name in ("image","speech","depth-model","output"):p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--duration",required=True,type=float)
    a=p.parse_args()
    print(render_cinematic(a.image,a.speech,a.depth_model,a.output,a.duration))

if __name__=="__main__":main()
