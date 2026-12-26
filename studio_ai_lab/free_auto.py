"""Offline, image-to-ad preview. No network access, hosted inference or paid fallback.

All executables/model files and a consented speaker reference are operator-provisioned.
A rendered preview is not an approval of accent, commercial claims or publication.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path


class FreeProductionError(RuntimeError):
    pass


def run(args: list[str], timeout: int = 120) -> bytes:
    # Keep cloud API credentials out of all children, and disable model-hub downloads.
    keep = {"PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL", "LD_LIBRARY_PATH", "SYSTEMROOT", "WINDIR"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", OMP_NUM_THREADS="6")
    try:
        result = subprocess.run(args, env=env, capture_output=True, timeout=timeout, check=True)
    except subprocess.TimeoutExpired as exc:
        raise FreeProductionError(f"Local stage timed out: {Path(args[0]).name}") from exc
    except subprocess.CalledProcessError as exc:
        raise FreeProductionError(f"Local stage failed: {Path(args[0]).name}: {exc.stderr[-700:].decode(errors='replace')}") from exc
    except OSError as exc:
        raise FreeProductionError(f"Local executable unavailable: {Path(args[0]).name}") from exc
    return result.stdout


def normalize(text: str) -> str:
    text = ''.join(c for c in unicodedata.normalize('NFKC', text) if unicodedata.category(c) not in ('Mn', 'Cf'))
    text = text.replace('ـ', '').translate(str.maketrans('أإآٱى','ااااي'))
    return ' '.join(text.split()).lower()


def parse_ocr(tsv: str) -> list[dict]:
    lines: dict[tuple, list] = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE):
        if row.get('level') != '5' or not row.get('text','').strip():
            continue
        try:
            confidence = float(row['conf'])
        except (ValueError, KeyError):
            continue
        key = tuple(row.get(k, '') for k in ('page_num','block_num','par_num','line_num'))
        lines.setdefault(key, []).append((row['text'].strip(), confidence))
    return [{'text': ' '.join(x[0] for x in words), 'confidence': round(sum(x[1] for x in words)/len(words),1),
             'words': [{'text': word, 'confidence': round(c, 1)} for word, c in words]} for words in lines.values()]


def storyboard(lines: list[dict]) -> dict:
    # Exact public shop domain is strong brand evidence; do not invent price/claims.
    words = [normalize(w['text']) for l in lines for w in l['words'] if w['confidence'] >= 62]
    trusted = ' '.join(words)
    full = ' '.join(normalize(l['text']) for l in lines)
    brand = bool(re.search(r'\bmaleh\s*\.\s*vip\b', trusted) or re.search(r'\bفاخر\s+من\s+الاخر\b', trusted))
    # Product name is spoken only if OCR gives corroborating product evidence.
    maleh = bool(brand and ('قباب' in trusted or re.search(r'\bمالح(?:ها)?\b', trusted)))
    heritage = 'تراثنا' in trusted
    if brand and maleh:
        script = 'هلا والله! شوفوا ويّاي، مالح فاخر من الآخر. طعم من تراثنا.' if heritage else 'هلا والله! شوفوا ويّاي، مالح فاخر من الآخر. شوفوا التفاصيل.'
        product = 'المالح'
    elif brand:
        script = 'هلا والله! شوفوا ويّاي هالعرض من فاخر من الآخر. اختاروا اللي يناسبكم.'
        product = None
    else:
        # Uncertain extractions always produce a neutral script; no guesses.
        script = 'هلا والله! شوفوا ويّاي هالتفاصيل. اختاروا اللي يناسبكم، وخذوا راحتكم.'
        product = None
    return {'script': script, 'brand': 'فاخر من الآخر' if brand else None,
            'product': product, 'visual_text': full, 'trusted_words': words,
            'price_spoken': False, 'language': 'ar', 'dialect_target': 'Emirati'}


def probe(path: Path) -> dict:
    return json.loads(run(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-show_streams','-show_format','-of','json',str(path)]))


def validate_audio(path: Path) -> float:
    info = probe(path)
    streams = [s for s in info['streams'] if s['codec_type'] == 'audio']
    dur = float(info['format']['duration'])
    if len(streams) != 1 or not 1.0 <= dur <= 45:
        raise FreeProductionError('Generated speech is missing or outside safe duration.')
    # PCM signal check, not subjective listening. 16-bit mono at 16 kHz.
    raw = run(['ffmpeg','-v','error','-nostdin','-protocol_whitelist','file,pipe','-i',str(path),'-vn','-ac','1','-ar','16000','-f','s16le','-'])
    import array
    signal = array.array('h'); signal.frombytes(raw)
    if not signal or max(abs(x) for x in signal) < 512 or math.sqrt(sum(x*x for x in signal)/len(signal)) < 60:
        raise FreeProductionError('Generated speech is silent or nearly silent.')
    return dur


def transcribe_local(path: Path, asr_dir: Path) -> str:
    if not asr_dir.is_dir():
        raise FreeProductionError('Offline speech recognition weights missing; no cloud fallback.')
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(str(asr_dir), device='cpu', compute_type='int8', cpu_threads=4, local_files_only=True)
        segments, _ = model.transcribe(str(path), language='ar', beam_size=5, condition_on_previous_text=False)
        return ' '.join(s.text.strip() for s in segments)
    except Exception as exc:
        raise FreeProductionError('Offline speech recognition failed; no cloud fallback.') from exc


def compare_words(expected: str, actual: str) -> dict:
    def tokenize(s): return re.findall(r'[\w]+', normalize(s))
    a,b=tokenize(expected),tokenize(actual)
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        new=[i]+[0]*len(b)
        for j,y in enumerate(b,1): new[j]=min(row[j]+1,new[j-1]+1,row[j-1]+(x!=y))
        row=new
    edits=row[-1]
    return {'expected_words':len(a),'word_edits':edits,'word_error_rate':round(edits/max(1,len(a)),3),
            'automatic_transcription_matches':edits==0,'human_listening_required':True}


def speech_quality(plan: dict, actual: str) -> dict:
    quality = compare_words(plan["script"], actual)
    # ASR is not a qualified dialect reviewer; this is only a coarse rejection gate.
    expected_terms = ["مالح", "فاخر", "الاخر"] if plan.get("product") == "المالح" else (["فاخر", "الاخر"] if plan.get("brand") else [])
    actual_words = set(re.findall(r"[\w]+", normalize(actual)))
    missing = [word for word in expected_terms if word not in actual_words]
    quality["missing_critical_terms"] = missing
    quality["automatic_gate_passed"] = quality["word_error_rate"] <= 0.2 and not missing
    return quality


def expressive_form(plan: dict) -> str:
    if plan.get("product") == "المالح" and "تراثنا" in plan["script"]:
        return "هَلا وَالله! ... شُوفُوا وَيّاي. ... مَالِح فَاخِر مِن الآخِر. ... طَعْم مِن تُرَاثْنا."
    return plan["script"].replace("!", "! ...").replace("،", ". ...").replace(". ", ". ... ")


def render(image: Path, speech: Path, output: Path, speech_duration: float) -> dict:
    duration=speech_duration+0.75
    frames=math.ceil(duration*30)
    filters=("[0:v]split[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
             "crop=1080:1920,gblur=sigma=40,eq=brightness=-0.22:saturation=0.83[back];"
             "[fg]scale=1030:1760:force_original_aspect_ratio=decrease:flags=lanczos[card];"
             "[back][card]overlay=(W-w)/2:(H-h)/2,setsar=1,scale=2160:3840,"
             f"zoompan=z='1+0.018*sin(on/{frames}*PI)':x=iw/2-iw/zoom/2:y=ih/2-ih/zoom/2:d={frames}:s=1080x1920:fps=30,format=yuv420p")
    run(['ffmpeg','-v','error','-nostdin','-y','-protocol_whitelist','file,pipe','-i',str(image),'-protocol_whitelist','file,pipe','-i',str(speech),
         '-filter_complex',filters,'-map','1:a:0','-c:v','libx264','-preset','veryfast','-crf','20','-threads','3','-c:a','aac','-b:a','160k',
         '-af','highpass=f=70,alimiter=limit=0.891,adelay=150:all=1,apad=pad_dur=0.6','-t',f'{duration:.4f}','-movflags','+faststart',str(output)],timeout=240)
    result = probe(output)
    video = next((s for s in result['streams'] if s['codec_type']=='video'),None)
    audio = next((s for s in result['streams'] if s['codec_type']=='audio'),None)
    if not video or not audio or video['codec_name']!='h264' or audio['codec_name']!='aac' or (video['width'],video['height'])!=(1080,1920):
        raise FreeProductionError('Output failed MP4 media verification.')
    return {'duration_seconds':round(float(result['format']['duration']),3),'width':1080,'height':1920,'fps':30,
            'video_codec':'h264','audio_codec':'aac','size_bytes':output.stat().st_size,'visual_method':'original image with camera motion; not neural image-to-video'}


def produce(image: Path, output_dir: Path, *, cli: Path, t3: Path, decoder: Path, reference: Path,
            tessdata: Path, asr_dir: Path, seed: int = 42) -> dict:
    if image.suffix.lower() not in {'.png','.jpg','.jpeg','.webp'} or not image.is_file():
        raise FreeProductionError('Only local PNG/JPEG/WebP image files are accepted.')
    if not all(x.is_file() for x in (cli,t3,decoder,reference,tessdata/'ara.traineddata',tessdata/'eng.traineddata')):
        raise FreeProductionError('Required offline models/reference missing; no paid fallback.')
    for exe in ('ffmpeg','ffprobe','tesseract'):
        if not shutil.which(exe): raise FreeProductionError(f'Required local executable missing: {exe}')
    output_dir.mkdir(parents=True, exist_ok=True)
    info=probe(image); v=next((s for s in info['streams'] if s['codec_type']=='video'), None)
    if not v or not 0<int(v['width'])*int(v['height'])<=25_000_000: raise FreeProductionError('Invalid image dimensions.')
    normalized=output_dir/'ocr.png'
    run(['ffmpeg','-v','error','-nostdin','-y','-protocol_whitelist','file,pipe','-i',str(image),'-frames:v','1',str(normalized)])
    tsv=run(['tesseract',str(normalized),'stdout','--tessdata-dir',str(tessdata),'-l','ara+eng','--psm','11','-c','tessedit_create_tsv=1'],timeout=90).decode('utf-8',errors='replace')
    lines=parse_ocr(tsv); plan=storyboard(lines)
    report={'cost_policy':'offline local computation only; no inference API or paid fallback', 'voice_model':'Chatterbox Multilingual v3 Q4 ggml port (MIT)',
            'plan':plan,'ocr_lines':lines,'status':'synthesizing','publication_approved':False}
    (output_dir/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    speech=output_dir/'speech.wav'
    candidates = []
    # Two bounded CPU-only attempts; choose using ASR, never spend API credit.
    for index, (spoken, candidate_seed, temp, cfg, exaggeration, steps) in enumerate([
            (plan["script"], seed, "0.65", "0.55", "0.55", "10"),
            (expressive_form(plan), (seed + 20261227) % (2**32), "0.45", "0.8", "0.45", "12"),
    ]):
        candidate = output_dir / f"candidate-{index+1}.wav"
        run([str(cli),'--model',str(t3),'--s3gen-gguf',str(decoder),'--language','ar','--reference-audio',str(reference),
             '--text',spoken,'--seed',str(candidate_seed),'--threads','6','--temp',temp,'--cfg-weight',cfg,'--exaggeration',exaggeration,'--cfm-steps',steps,'--n-predict','440','--out',str(candidate)],timeout=600)
        dur=validate_audio(candidate)
        actual=transcribe_local(candidate,asr_dir)
        quality=speech_quality(plan,actual)
        candidates.append((candidate, dur, actual, quality))
        if quality["automatic_gate_passed"]:
            break
    best = min(candidates, key=lambda c: (not c[3]["automatic_gate_passed"], len(c[3]["missing_critical_terms"]), c[3]["word_error_rate"]))
    shutil.copyfile(best[0], speech)
    _, dur, actual, quality = best
    report["attempts"] = [{"transcript": c[2], "quality": c[3]} for c in candidates]
    report['speech_transcript']=actual
    report['speech_quality']=quality
    report['status']='preview_only' if quality["automatic_gate_passed"] else 'rejected_speech'
    report['video']=render(image,speech,output_dir/'preview.mp4',dur)
    (output_dir/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report


def main():
    p=argparse.ArgumentParser(description='Strict offline image-to-video preview')
    for name in ('image','output-dir','cli','t3','decoder','reference','tessdata','asr-dir'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--seed',type=int,default=42)
    a=p.parse_args(); print(json.dumps(produce(a.image.resolve(),a.output_dir.resolve(),cli=a.cli.resolve(),t3=a.t3.resolve(),decoder=a.decoder.resolve(),reference=a.reference.resolve(),tessdata=a.tessdata.resolve(),asr_dir=a.asr_dir.resolve(),seed=a.seed),ensure_ascii=False,indent=2))


if __name__=='__main__': main()
