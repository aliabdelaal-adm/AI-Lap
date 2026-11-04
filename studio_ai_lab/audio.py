from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path
from typing import Any


class AudioInputError(RuntimeError):
    pass


def _media_environment() -> dict[str, str]:
    return {
        key: os.environ[key]
        for key in ("PATH", "HOME", "LANG", "LC_ALL", "LD_LIBRARY_PATH")
        if key in os.environ
    }


async def _run(command: list[str], timeout: float) -> tuple[int, bytes, bytes]:
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_media_environment(),
        )
    except OSError as exc:
        raise AudioInputError(f"Unable to start {Path(command[0]).name}") from exc
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
    except BaseException:
        process.kill()
        await process.wait()
        raise
    return process.returncode or 0, stdout, stderr


async def _probe(path: Path, ffprobe: str) -> dict[str, Any]:
    code, stdout, _ = await _run(
        [
            ffprobe, "-v", "error", "-protocol_whitelist", "file,pipe,crypto,data",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,sample_rate,channels",
            "-of", "json", str(path),
        ],
        timeout=30,
    )
    if code:
        raise AudioInputError("Audio file could not be decoded")
    try:
        result = json.loads(stdout)
        audio_stream = next(
            stream for stream in result["streams"] if stream.get("codec_type") == "audio"
        )
        duration = float(result["format"]["duration"])
    except (KeyError, StopIteration, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AudioInputError("Audio file has no readable audio stream or duration") from exc
    if duration <= 0:
        raise AudioInputError("Audio duration must be positive")
    return {"duration": duration, **audio_stream}


async def convert_to_upstream_wav(
    source: Path,
    destination: Path,
    *,
    max_duration_seconds: float,
    max_input_bytes: int,
    max_output_bytes: int,
) -> dict[str, float | int | str]:
    """Convert an uploaded audio file to mono PCM16/16 kHz without changing it."""
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ffmpeg is None or ffprobe is None:
        raise AudioInputError("ffmpeg and ffprobe are required for audio conversion")
    if not source.is_file() or source.stat().st_size == 0:
        raise AudioInputError("Audio input is missing or empty")
    if source.stat().st_size > max_input_bytes:
        raise AudioInputError(f"Audio input exceeds {max_input_bytes} bytes")
    source_info = await _probe(source, ffprobe)
    if source_info["duration"] > max_duration_seconds:
        raise AudioInputError(
            f"Audio duration {source_info['duration']:.2f}s exceeds "
            f"{max_duration_seconds:.2f}s"
        )
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    code, _, _ = await _run(
        [
            ffmpeg, "-nostdin", "-v", "error", "-y",
            "-protocol_whitelist", "file,pipe,crypto,data",
            "-i", str(source), "-map", "0:a:0", "-vn",
            "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
            "-map_metadata", "-1", str(destination),
        ],
        timeout=180,
    )
    if code != 0:
        destination.unlink(missing_ok=True)
        raise AudioInputError("Audio conversion to WAV failed")
    try:
        output_info = await _probe(destination, ffprobe)
        output_size = destination.stat().st_size
        if (
            output_info.get("sample_rate") != "16000"
            or output_info.get("channels") != 1
            or output_info.get("codec_name") not in (None, "pcm_s16le")
        ):
            raise AudioInputError("Converted WAV does not match upstream format")
        if output_size > max_output_bytes:
            raise AudioInputError(
                f"Converted WAV exceeds {max_output_bytes} bytes"
            )
        if output_info["duration"] > max_duration_seconds + 0.05:
            raise AudioInputError("Converted WAV exceeds the configured duration")
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    return {
        "duration_seconds": float(output_info["duration"]),
        "size_bytes": output_size,
        "sample_rate": 16000,
        "channels": 1,
        "codec": "pcm_s16le",
    }
