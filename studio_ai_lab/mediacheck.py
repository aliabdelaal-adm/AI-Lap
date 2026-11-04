from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path


class OutputValidationError(RuntimeError):
    pass


def _media_environment() -> dict[str, str]:
    return {
        key: os.environ[key]
        for key in ("PATH", "HOME", "LANG", "LC_ALL", "LD_LIBRARY_PATH")
        if key in os.environ
    }


async def _run(*args: str, timeout: float) -> tuple[int, str, str]:
    process = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_media_environment(),
    )
    try:
        out, err = await asyncio.wait_for(process.communicate(), timeout)
    except BaseException:
        process.kill()
        await process.wait()
        raise
    return process.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")


async def validate_mp4(path: Path, timeout: float = 600.0) -> dict[str, float | int]:
    """Probe and fully decode an MP4; raise OutputValidationError on any doubt."""
    if not path.is_file() or path.stat().st_size == 0:
        raise OutputValidationError("Engine output file is missing or empty")
    ffprobe, ffmpeg = shutil.which("ffprobe"), shutil.which("ffmpeg")
    if ffprobe is None or ffmpeg is None:
        raise OutputValidationError("ffmpeg/ffprobe are required to validate output")
    try:
        code, out, _ = await _run(
            ffprobe, "-v", "error", "-print_format", "json",
            "-show_streams", "-show_format", str(path),
            timeout=timeout,
        )
        if code != 0:
            raise OutputValidationError("Engine output is not a readable media file")
        info = json.loads(out)
        streams = info.get("streams", [])
        video = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
        if video is None or int(video.get("width", 0)) <= 0 or int(video.get("height", 0)) <= 0:
            raise OutputValidationError("Engine output has no valid video stream")
        if audio is None:
            raise OutputValidationError("Engine output has no audio stream")
        duration = float(info.get("format", {}).get("duration") or 0)
        if duration <= 0:
            raise OutputValidationError("Engine output has no duration")
        code, _, err = await _run(
            ffmpeg, "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-",
            timeout=timeout,
        )
        if code != 0 or err.strip():
            raise OutputValidationError("Engine output failed full decode")
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        raise OutputValidationError("Engine output metadata is unreadable") from exc
    except asyncio.TimeoutError as exc:
        raise OutputValidationError("Output validation timed out") from exc
    return {
        "duration": duration,
        "width": int(video["width"]),
        "height": int(video["height"]),
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "audio_sample_rate": int(audio.get("sample_rate", 0) or 0),
        "audio_channels": int(audio.get("channels", 0) or 0),
    }
