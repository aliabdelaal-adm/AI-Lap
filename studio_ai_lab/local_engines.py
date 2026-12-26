"""Local-only video engines. No billing, hosted inference or automatic downloads."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from studio_ai_lab.engine import EngineUnavailable, UnconfiguredEngine

log = logging.getLogger(__name__)
FPS = 25
MAX_SECONDS = 60.0
ASPECTS = {"portrait": (720, 1280), "landscape": (1280, 720), "square": (720, 720)}
# Limit CPU work across all accounts in this process.
CPU_SLOTS = asyncio.Semaphore(1)
GPU_SLOTS = asyncio.Semaphore(1)


async def run_local(args: list[str], *, timeout: int, cwd: Path | None = None,
                    env: dict[str, str] | None = None) -> bytes:
    try:
        process = await asyncio.create_subprocess_exec(
            *args, cwd=cwd, env=env, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise EngineUnavailable("Required local executable is unavailable.") from exc
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
    except (asyncio.CancelledError, asyncio.TimeoutError):
        if process.returncode is None:
            process.kill()
        await process.communicate()
        raise
    if process.returncode:
        log.warning("Local renderer failed (%s): %s", Path(args[0]).name,
                    stderr[-2000:].decode(errors="replace"))
        raise EngineUnavailable("Local renderer could not process the input files. Check supported media and server resources.")
    return stdout


class LocalVideoEngine:
    def __init__(self) -> None:
        self.ffmpeg = shutil.which("ffmpeg")
        self.ffprobe = shutil.which("ffprobe")

    @property
    def available(self) -> bool:
        return bool(self.ffmpeg and self.ffprobe)

    async def probe(self, media: Path, *, image: bool = False) -> dict[str, Any]:
        if not self.available:
            raise EngineUnavailable("Install FFmpeg and FFprobe on the existing server (no API key).")
        args = [self.ffprobe, "-v", "error", "-protocol_whitelist", "file,pipe",
                "-show_streams", "-show_format", "-of", "json", str(media)]
        try:
            info = json.loads(await run_local(args, timeout=20))
            if image:
                stream = next(s for s in info["streams"] if s["codec_type"] == "video")
                w, h = int(stream["width"]), int(stream["height"])
                if not (0 < w <= 8192 and 0 < h <= 8192 and w*h <= 25_000_000):
                    raise EngineUnavailable("Image dimensions exceed the local renderer limit.")
            else:
                stream = next(s for s in info["streams"] if s["codec_type"] == "audio")
                duration = float(stream.get("duration") or info["format"]["duration"])
                if not math.isfinite(duration) or not 0.5 <= duration <= MAX_SECONDS:
                    raise EngineUnavailable("Audio duration must be between 0.5 and 60 seconds.")
                info["audio_duration"] = duration
        except (KeyError, StopIteration, ValueError, TypeError) as exc:
            raise EngineUnavailable("Could not decode the uploaded media.") from exc
        return info

    async def generate(self, config: dict[str, Any], inputs: dict[str, Path],
                       output_dir: Path) -> Path:
        async with CPU_SLOTS:
            await self.probe(inputs["image"], image=True)
            duration = (await self.probe(inputs["audio"]))["audio_duration"]
            images = [inputs["image"]]
            if "product_image" in inputs:
                await self.probe(inputs["product_image"], image=True)
                images.append(inputs["product_image"])
            width, height = ASPECTS[config.get("aspect", "portrait")]
            frames = math.ceil(duration * FPS)
            segments = [frames] if len(images) == 1 else [frames // 2, frames - frames // 2]
            args = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                    "-filter_complex_threads", "1"]
            for image in images:
                args += ["-threads", "2", "-protocol_whitelist", "file,pipe", "-i", str(image)]
            args += ["-protocol_whitelist", "file,pipe", "-i", str(inputs["audio"])]
            filters = []
            for index, count in enumerate(segments):
                # Blurred edge-fill preserves the supplied product photo's entire frame.
                # A restrained camera push adds motion; it is not neural generation.
                filters += [
                    f"[{index}:v]split[bg{index}][fg{index}]",
                    f"[bg{index}]scale={width}:{height}:force_original_aspect_ratio=increase,"
                    f"crop={width}:{height},boxblur=16:2[blur{index}]",
                    f"[fg{index}]scale={width}:{height}:force_original_aspect_ratio=decrease[fit{index}]",
                    f"[blur{index}][fit{index}]overlay=(W-w)/2:(H-h)/2:shortest=1,"
                    f"setsar=1,zoompan=z='min(1+on*0.00045,1.055)':"
                    f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={count}:s={width}x{height}:fps={FPS},"
                    f"format=yuv420p,setsar=1[v{index}]"
                ]
            if len(images) == 2:
                filters.append("[v0][v1]concat=n=2:v=1:a=0[vout]")
                video_map = "[vout]"
            else:
                video_map = "[v0]"
            output = output_dir / "advertisement.mp4"
            args += ["-filter_complex", ";".join(filters), "-map", video_map,
                     "-map", f"{len(images)}:a:0", "-c:v", "libx264", "-preset", "veryfast",
                     "-crf", "21", "-threads", "2", "-c:a", "aac", "-b:a", "160k",
                     "-ar", "48000", "-t", f"{duration:.6f}", "-movflags", "+faststart",
                     "-map_metadata", "-1", str(output)]
            try:
                await run_local(args, timeout=360)
                if not output.is_file() or output.stat().st_size == 0:
                    raise EngineUnavailable("FFmpeg produced no video.")
                return output
            except BaseException:
                output.unlink(missing_ok=True)
                raise


class InfiniteTalkLocalEngine:
    """Explicit opt-in wrapper around the upstream single-person CLI.

    Model assets must be installed/reviewed by the operator, never downloaded by
    a job. Tested adapter contract only; no GPU inference has been validated yet.
    """
    def __init__(self, media_engine: LocalVideoEngine) -> None:
        self.media_engine = media_engine
        self.root = os.environ.get("STUDIO_INFINITETALK_ROOT")
        self.python = os.environ.get("STUDIO_INFINITETALK_PYTHON", sys.executable)
        self.ckpt = os.environ.get("STUDIO_INFINITETALK_WAN")
        self.wav2vec = os.environ.get("STUDIO_INFINITETALK_WAV2VEC")
        self.weights = os.environ.get("STUDIO_INFINITETALK_WEIGHTS")
        self.approved = os.environ.get("STUDIO_INFINITETALK_ENABLED") == "1"

    @property
    def available(self) -> bool:
        return bool(self.approved and self.root and self.ckpt and self.wav2vec and self.weights
                    and (Path(self.root)/"generate_infinitetalk.py").is_file()
                    and Path(self.ckpt).is_dir() and Path(self.wav2vec).is_dir()
                    and Path(self.weights).is_file() and self.media_engine.available)

    async def generate(self, config: dict[str, Any], inputs: dict[str, Path],
                       output_dir: Path) -> Path:
        if not self.available:
            return await UnconfiguredEngine().generate(config, inputs, output_dir)
        if "product_image" in inputs:
            raise EngineUnavailable("InfiniteTalk supports one reference image. Use local-ad for a separate product image.")
        async with GPU_SLOTS:
            await self.media_engine.probe(inputs["image"], image=True)
            await self.media_engine.probe(inputs["audio"])
            root = Path(self.root).resolve()
            # Do not expose the service's API tokens or unrelated credentials.
            allowed = {"PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "TEMP", "TMP",
                       "SYSTEMROOT", "WINDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                       "LD_LIBRARY_PATH", "CUDA_HOME", "CUDA_PATH", "CUDA_VISIBLE_DEVICES",
                       "HF_HOME", "XDG_CACHE_HOME", "PYTHONPATH", "LANG", "LC_ALL"}
            env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
            env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                       HF_DATASETS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
            try:
                await run_local([self.python, "-c",
                                 "import torch; raise SystemExit(0 if torch.cuda.is_available() else 1)"],
                                timeout=120, cwd=root, env=env)
            except EngineUnavailable as exc:
                raise EngineUnavailable("No usable CUDA device in the configured InfiniteTalk Python environment.") from exc
            # Normalize customer media before passing it to upstream.
            audio = output_dir/"speech.wav"
            image = output_dir/"portrait.png"
            meta = output_dir/"input.json"
            basename = output_dir/"generated"
            ffmpeg = self.media_engine.ffmpeg
            try:
                await run_local([ffmpeg, "-v", "error", "-nostdin", "-y", "-protocol_whitelist",
                                 "file,pipe", "-i", str(inputs["audio"]), "-ac", "1", "-ar", "16000",
                                 "-c:a", "pcm_s16le", str(audio)], timeout=120)
                await run_local([ffmpeg, "-v", "error", "-nostdin", "-y", "-protocol_whitelist",
                                 "file,pipe", "-i", str(inputs["image"]), "-frames:v", "1",
                                 "-vf", "scale=1280:1280:force_original_aspect_ratio=decrease",
                                 str(image)], timeout=120)
                meta.write_text(json.dumps({"prompt": config["scene"], "cond_video": str(image),
                                           "cond_audio": {"person1": str(audio)}}),
                                encoding="utf-8")
                args = [self.python, str(root/"generate_infinitetalk.py"),
                        "--ckpt_dir", str(Path(self.ckpt).resolve()),
                        "--wav2vec_dir", str(Path(self.wav2vec).resolve()),
                        "--infinitetalk_dir", str(Path(self.weights).resolve()),
                        "--input_json", str(meta), "--size", "infinitetalk-480",
                        "--sample_steps", "40", "--mode", "streaming", "--motion_frame", "9",
                        "--num_persistent_param_in_dit", "0", "--audio_mode", "localfile",
                        "--base_seed", str(42 if config.get("seed") is None else config["seed"]),
                        "--audio_save_dir", str(output_dir/"audio_embeddings"),
                        "--save_file", str(basename)]
                await run_local(args, timeout=3600, cwd=root, env=env)
                output = basename.with_suffix(".mp4")
                if not output.is_file() or output.stat().st_size == 0:
                    raise EngineUnavailable("InfiniteTalk produced no MP4 output.")
                # Reject empty, malformed, or non-video output rather than claim success.
                await self.media_engine.probe(output, image=True)
                await self.media_engine.probe(output)
                return output
            finally:
                for temporary in (audio, image, meta):
                    temporary.unlink(missing_ok=True)
                shutil.rmtree(output_dir/"audio_embeddings", ignore_errors=True)


class FreeAutoEngine:
    """One local image -> OCR -> script -> reference-conditioned speech -> MP4.

    Opt-in: a consented reference and pinned local model files must be provisioned
    separately. Never downloads models, invokes a paid service, or publishes media.
    """
    module = "studio_ai_lab.free_auto"
    timeout = 1800

    def __init__(self, media_engine: LocalVideoEngine) -> None:
        self.media_engine = media_engine
        self.enabled = os.environ.get("STUDIO_FREE_AUTO_ENABLED") == "1"
        self.python = os.environ.get("STUDIO_FREE_AUTO_PYTHON", sys.executable)
        self.assets = {
            option: os.environ.get("STUDIO_FREE_AUTO_" + setting)
            for option, setting in {
                "cli": "CLI", "t3": "T3", "decoder": "DECODER",
                "reference": "REFERENCE", "tessdata": "TESSDATA",
                "asr-dir": "ASR",
            }.items()
        }

    @property
    def available(self) -> bool:
        if not self.enabled or not self.media_engine.available or not shutil.which("tesseract") or not all(self.assets.values()):
            return False
        paths = {k: Path(v) for k, v in self.assets.items()}
        return (all(paths[k].is_file() for k in ("cli", "t3", "decoder", "reference"))
                and os.access(paths["cli"], os.X_OK)
                and paths["asr-dir"].is_dir()
                and all((paths["tessdata"] / f"{lang}.traineddata").is_file() for lang in ("ara", "eng"))
                and Path(self.python).is_file())

    async def generate(self, config: dict[str, Any], inputs: dict[str, Path],
                       output_dir: Path) -> Path:
        if not self.available:
            raise EngineUnavailable("Offline image-to-video models and an authorized reference are not configured on this server. No cloud fallback.")
        if set(inputs) != {"image"}:
            raise EngineUnavailable("Free Auto accepts one image only.")
        async with CPU_SLOTS:
            await self.media_engine.probe(inputs["image"], image=True)
            root = Path(__file__).resolve().parent.parent
            allowed = {"PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "TEMP", "TMP",
                       "SYSTEMROOT", "WINDIR", "LD_LIBRARY_PATH", "LANG", "LC_ALL"}
            env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
            env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                       HF_DATASETS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
            args = [self.python, "-m", self.module,
                    "--image", str(inputs["image"].resolve()),
                    "--output-dir", str(output_dir.resolve()),
                    "--seed", str(config.get("seed") if config.get("seed") is not None else 42)]
            for option, value in self.assets.items():
                args += ["--" + option, str(Path(value).resolve())]
            try:
                await run_local(args, timeout=self.timeout, cwd=root, env=env)
                output = output_dir / "preview.mp4"
                report = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
                if not report.get("speech_quality", {}).get("automatic_gate_passed"):
                    raise EngineUnavailable("Local speech failed automatic pronunciation screening. Preview withheld; review the quality report. No paid fallback.")
                if not output.is_file() or not output.stat().st_size:
                    raise EngineUnavailable("Local production produced no valid preview.")
                return output
            except BaseException:
                (output_dir / "preview.mp4").unlink(missing_ok=True)
                raise



class CinematicAutoEngine(FreeAutoEngine):
    """A3S Arabic-UAE and depth-aware 2.5D cinematography, CPU only."""
    module = "studio_ai_lab.cinematic_auto"
    timeout = 2400

    def __init__(self, media_engine: LocalVideoEngine) -> None:
        self.media_engine = media_engine
        self.enabled = os.environ.get("STUDIO_CINEMATIC_ENABLED") == "1"
        self.python = os.environ.get("STUDIO_CINEMATIC_PYTHON",sys.executable)
        self.assets = {option: os.environ.get("STUDIO_CINEMATIC_" + key)
                       for option,key in {"a3s":"A3S","depth":"DEPTH","tessdata":"TESSDATA","asr":"ASR"}.items()}

    @property
    def available(self) -> bool:
        if not self.enabled or not self.media_engine.available or not shutil.which("tesseract") or not all(self.assets.values()):
            return False
        paths={key:Path(value) for key,value in self.assets.items()}
        return (paths["depth"].is_file() and (paths["a3s"]/"model.safetensors").is_file()
                and (paths["a3s"]/"speech_tokenizer/model.safetensors").is_file()
                and paths["asr"].is_dir()
                and all((paths["tessdata"]/(language+".traineddata")).is_file() for language in ("ara","eng"))
                and Path(self.python).is_file())


class LocalEngineRouter:
    def __init__(self) -> None:
        self.cpu = LocalVideoEngine()
        self.gpu = InfiniteTalkLocalEngine(self.cpu)
        self.auto = FreeAutoEngine(self.cpu)
        self.cinematic = CinematicAutoEngine(self.cpu)

    def capabilities(self) -> list[dict[str, Any]]:
        return [
            {"id": "cinematic-auto", "configured": self.cinematic.available, "kind": "offline-depth-aware-2.5D-preview",
             "paid_api": False, "gpu_required": False, "human_voice_review_required": True},
            {"id": "free-auto", "configured": self.auto.available, "kind": "offline-image-to-ad-preview",
             "paid_api": False, "gpu_required": False, "human_voice_review_required": True},
            {"id": "local-ad", "configured": self.cpu.available, "kind": "motion-graphics",
             "paid_api": False, "gpu_required": False},
            {"id": "infinitetalk", "configured": self.gpu.available, "kind": "generative-talking-video",
             "paid_api": False, "gpu_required": True, "gpu_inference_verified": False},
        ]

    async def generate(self, config: dict[str, Any], inputs: dict[str, Path],
                       output_dir: Path) -> Path:
        if config["model"] == "cinematic-auto":
            return await self.cinematic.generate(config, inputs, output_dir)
        if config["model"] == "free-auto":
            return await self.auto.generate(config, inputs, output_dir)
        if config["model"] == "local-ad":
            return await self.cpu.generate(config, inputs, output_dir)
        if config["model"] == "infinitetalk":
            return await self.gpu.generate(config, inputs, output_dir)
        raise EngineUnavailable("Unknown engine; no external API fallback is allowed.")
