"""Single-image offline production with explicit UAE-dialect voice and 2.5D visuals."""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
from pathlib import Path

from studio_ai_lab.free_auto import (
    FreeProductionError, run, probe, parse_ocr, storyboard, speech_quality,
    validate_audio, transcribe_local
)

def ocr_boxes(tsv: str):
    out=[]
    for row in csv.DictReader(io.StringIO(tsv),delimiter="\t",quoting=csv.QUOTE_NONE):
        try:
            if row["level"] == "5" and float(row["conf"]) >= 45 and row["text"].strip():
                out.append(tuple(int(row[k]) for k in ("left","top","width","height")))
        except (ValueError,KeyError): continue
    return out

def image_plan(image: Path, directory: Path, tessdata: Path):
    if image.suffix.lower() not in {".png",".jpg",".jpeg",".webp"} or not image.is_file():
        raise FreeProductionError("Only local PNG, JPEG and WebP images are supported.")
    info=probe(image)
    v=next((s for s in info["streams"] if s["codec_type"]=="video"),None)
    if not v or not 0<int(v["width"])*int(v["height"])<=25_000_000:
        raise FreeProductionError("Invalid image dimensions")
    # Same orientation for OCR and depth renderer; preserve all original artwork.
    from PIL import Image, ImageOps
    norm=directory/"normalized.png"
    with Image.open(image) as im:
        ImageOps.exif_transpose(im).convert("RGB").save(norm)
    tsv=run(["tesseract",str(norm),"stdout","--tessdata-dir",str(tessdata),"-l","ara+eng",
             "--psm","11","-c","tessedit_create_tsv=1"],timeout=90).decode("utf-8",errors="replace")
    # Different decoder color conversions may expose otherwise missed lettering.
    # Merge both readings; don't add claims not supported by OCR.
    alt=directory/"ocr-ffmpeg.png"
    run(["ffmpeg","-v","error","-nostdin","-y","-protocol_whitelist","file,pipe",
         "-i",str(image),"-frames:v","1",str(alt)],timeout=60)
    other=run(["tesseract",str(alt),"stdout","--tessdata-dir",str(tessdata),"-l","ara+eng",
               "--psm","11","-c","tessedit_create_tsv=1"],timeout=90).decode("utf-8",errors="replace")
    lines=parse_ocr(tsv)+parse_ocr(other); plan=storyboard(lines)
    # Coordinates are used only when the decoded orientations match.
    with Image.open(alt) as ai, Image.open(norm) as ni:
        if ai.size==ni.size: boxes=ocr_boxes(tsv)+ocr_boxes(other)
        else: boxes=ocr_boxes(tsv)
    return norm,plan,list(dict.fromkeys(boxes))

def produce(image: Path, output_dir: Path, *, a3s: Path, depth: Path, tessdata: Path,
            asr: Path, seed: int=42) -> dict:
    if not depth.is_file() or not (a3s/"model.safetensors").is_file() or not (a3s/"speech_tokenizer/model.safetensors").is_file():
        raise FreeProductionError("Required local models missing; no cloud fallback.")
    if not all((tessdata/(lang+".traineddata")).is_file() for lang in ("ara","eng")) or not asr.is_dir():
        raise FreeProductionError("Local OCR/speech-check assets missing.")
    for exe in ("ffmpeg","ffprobe","tesseract"):
        if not shutil.which(exe): raise FreeProductionError(f"Missing local executable: {exe}")
    with depth.open("rb") as fp:
        if hashlib.file_digest(fp, "sha256").hexdigest() != "afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c":
            raise FreeProductionError("Pinned local depth model hash mismatch")
    output_dir.mkdir(parents=True,exist_ok=True)
    norm,plan,boxes=image_plan(image,output_dir,tessdata)
    report={"plan":plan,"status":"synthesizing","publication_approved":False,"cost_policy":"local only; no paid API or fallback",
            "voice":{"model":"A3S","language":"arabic-uae","speaker":"hanouf","reference_clone":False},
            "automatic_speech_check":"ASR rejects likely errors; human accent review remains necessary"}
    path=output_dir/"report.json"
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    attempts=[]
    # Punctuation & explicit spacing encourage an announcer's delivery.
    first=plan["script"].replace("،", " ... ")
    second=plan["script"].replace("،", ". ").replace("مالح فاخر","مَالِح، فَاخِر")
    for i,text in enumerate((first,second)):
        voice=output_dir/f"take-{i+1}.wav"
        run([sys.executable,"-m","studio_ai_lab.a3s_voice","--model-dir",str(a3s),
             "--text",text,"--output",str(voice),"--seed",str((seed+17*i)%(2**32))],timeout=900)
        duration=validate_audio(voice)
        heard=transcribe_local(voice,asr)
        quality=speech_quality(plan,heard)
        attempts.append((voice,duration,heard,quality))
        report["attempts"]=[{"transcription":a[2],"quality":a[3]} for a in attempts]
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
        if quality["automatic_gate_passed"]: break
    chosen=min(attempts,key=lambda a:(not a[3]["automatic_gate_passed"],len(a[3]["missing_critical_terms"]),a[3]["word_error_rate"]))
    voice,duration,heard,quality=chosen
    speech=output_dir/"speech.wav";shutil.copyfile(voice,speech)
    report.update(speech_transcript=heard,speech_quality=quality,status="rendering")
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    # Decode/render after the speech child exits so model memory doesn't accumulate.
    from studio_ai_lab.cinematic import render_cinematic
    output=output_dir/"preview.mp4"
    report["video"]=render_cinematic(norm,speech,depth,output,duration,boxes=boxes)
    media=probe(output)
    video=next((s for s in media["streams"] if s["codec_type"]=="video"),None)
    audio=next((s for s in media["streams"] if s["codec_type"]=="audio"),None)
    if not video or not audio or video["codec_name"]!="h264" or audio["codec_name"]!="aac" or (video["width"],video["height"])!=(1080,1920):
        raise FreeProductionError("Invalid exported MP4")
    report["status"]="preview_only" if quality["automatic_gate_passed"] else "rejected_speech"
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for param in ("image","output-dir","a3s","depth","tessdata","asr"):
        p.add_argument("--"+param,type=Path,required=True)
    p.add_argument("--seed",type=int,default=42)
    a=p.parse_args()
    print(json.dumps(produce(a.image.resolve(),a.output_dir.resolve(),a3s=a.a3s.resolve(),
         depth=a.depth.resolve(),tessdata=a.tessdata.resolve(),asr=a.asr.resolve(),seed=a.seed),ensure_ascii=False))

if __name__=="__main__":main()
