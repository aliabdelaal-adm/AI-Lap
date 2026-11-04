#!/usr/bin/env python3
"""Run one explicitly authorized GPU smoke generation and write an evidence report.

This command never downloads models. It refuses to generate unless --run and
--rights-attested are both supplied, and requires user-selected image/WAV paths.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from studio_ai_lab.infinitetalk import InfiniteTalkEngine, InfiniteTalkSettings
from studio_ai_lab.media import detect_media_type
from studio_ai_lab.mediacheck import validate_mp4
from studio_ai_lab.preflight import run_preflight


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _gpu_stats() -> list[dict[str, Any]]:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return []
    result = subprocess.run(
        [
            executable,
            "--query-gpu=index,name,memory.used,memory.total,driver_version",
            "--format=csv,noheader,nounits",
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if result.returncode:
        return []
    devices = []
    for row in result.stdout.splitlines():
        parts = [part.strip() for part in row.split(",")]
        if len(parts) == 5:
            index, name, used, total, driver = parts
            devices.append(
                {
                    "index": int(index),
                    "name": name,
                    "memory_used_mib": int(used),
                    "memory_total_mib": int(total),
                    "driver_version": driver,
                }
            )
    return devices


async def _watch_memory(stop: asyncio.Event) -> dict[str, Any]:
    samples: list[list[dict[str, Any]]] = []
    while not stop.is_set():
        try:
            sample = await asyncio.to_thread(_gpu_stats)
            if sample:
                samples.append(sample)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=0.5)
        except asyncio.TimeoutError:
            pass
    flattened = [item for sample in samples for item in sample]
    return {
        "sampling_interval_seconds": 0.5,
        "scope": "whole-device memory; other processes may contribute",
        "peak_used_mib": max(
            (item["memory_used_mib"] for item in flattened), default=None
        ),
        "peak_total_mib": max(
            (item["memory_total_mib"] for item in flattened), default=None
        ),
        "samples": len(samples),
    }


def _probe_image(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"Image file not found: {path}")
    with path.open("rb") as image:
        kind = detect_media_type(image.read(32), "image", path.name)
    if kind is None:
        raise ValueError("Image must have a supported PNG, JPEG, or WebP signature")
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise ValueError("ffprobe is required to validate the input image")
    result = subprocess.run(
        [
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,width,height", "-of", "json", str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise ValueError("Image cannot be decoded by ffprobe")
    info = json.loads(result.stdout)
    streams = info.get("streams", [])
    if not streams or not streams[0].get("width") or not streams[0].get("height"):
        raise ValueError("Image has no decodable image stream")
    return {
        "format": kind,
        "width": streams[0]["width"],
        "height": streams[0]["height"],
        "size_bytes": path.stat().st_size,
        "sha256": _sha256(path),
    }


def _runtime_info(report: dict[str, Any]) -> dict[str, Any]:
    checks = report["checks"]
    def matching(prefix: str) -> list[str]:
        return [
            f"{item['name']}: {item['detail']}"
            for item in checks
            if item["category"] in ("software", "resources")
            and item["status"] in ("pass", "info")
            and (item["name"].startswith(prefix) or item["name"] == prefix)
        ]
    return {
        "web_python": report["paths"]["web_python"],
        "engine_python": report["paths"]["engine_python"],
        "software_probe": report.get("software_probe"),
        "engine_python_version_and_packages": matching("engine Python")
        + matching("torch")
        + matching("xformers")
        + matching("flash_attn")
        + matching("torch CUDA"),
        "gpu_driver_and_memory": matching("GPU "),
    }


async def _run(args: argparse.Namespace) -> int:
    if not args.run or not args.rights_attested:
        raise ValueError("Generation requires both --run and --rights-attested")
    image = args.image.resolve(strict=True)
    audio = args.audio.resolve(strict=True)
    output_dir = args.output.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError(f"Output directory is not empty: {output_dir}")
    image_info = _probe_image(image)
    if audio.suffix.lower() != ".wav":
        raise ValueError("--audio must be a WAV recording; no implicit sample substitution")
    if not audio.is_file() or audio.stat().st_size == 0:
        raise ValueError(f"WAV recording is missing or empty: {audio}")

    preflight = run_preflight()
    if not preflight["ok"]:
        print(json.dumps(preflight, indent=2))
        print("GPU smoke generation not run; resolve the preflight failures above.")
        return preflight["exit_code"] or 1
    settings = InfiniteTalkSettings.from_env()
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    engine = InfiniteTalkEngine(settings, profile=True)
    before = _gpu_stats()
    stop = asyncio.Event()
    memory_task = asyncio.create_task(_watch_memory(stop))
    started = time.perf_counter()
    try:
        output = await engine.generate(
            {
                "scene": args.prompt,
                "seed": args.seed,
                "job_id": "authorized-gpu-smoke",
            },
            {"image": image, "audio": audio},
            output_dir,
        )
    finally:
        elapsed = time.perf_counter() - started
        stop.set()
        memory = await memory_task
    after = _gpu_stats()
    media_info = await validate_mp4(output)
    try:
        receipt_path = settings.wan_dir.parent / "download-receipt.json"
        receipt = json.loads(receipt_path.read_text()) if receipt_path.is_file() else None
    except (OSError, json.JSONDecodeError):
        receipt = None
    profile = engine.last_profile
    initialization = sum(
        float(profile.get(key, 0))
        for key in (
            "pipeline_initialization_seconds",
            "audio_encoder_initialization_seconds",
            "vram_setup_seconds",
        )
    )
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_commit": engine.version,
        "weights_receipt": str(receipt_path) if receipt else None,
        "weights_receipt_contents": receipt,
        "settings": {
            "size": settings.size,
            "mode": settings.mode,
            "sample_steps": settings.sample_steps,
            "motion_frame": settings.motion_frame,
            "seed": args.seed,
            "low_vram": settings.low_vram,
            "teacache": settings.use_teacache,
            "quant": settings.quant,
            "timeout_seconds": settings.timeout_seconds,
        },
        "runtime": _runtime_info(preflight),
        "gpu_before": before,
        "gpu_after": after,
        "gpu_memory": memory,
        "timings": {
            "engine_wall_seconds": elapsed,
            "initialization_seconds": initialization,
            "generation_seconds": profile.get("model_generation_seconds"),
            **profile,
        },
        "input_image": image_info,
        "input_audio": {
            "format": "WAV",
            "size_bytes": audio.stat().st_size,
            "sha256": _sha256(audio),
            "rights_attested_by_operator": True,
        },
        "converted_audio": engine.last_audio_info,
        "output_video": str(output),
        "output_size_bytes": output.stat().st_size,
        "output_sha256": _sha256(output),
        "output_validation": media_info,
        "human_evaluation": {
            "lip_sync": "pending human review",
            "face_stability": "pending human review",
            "arabic_audio_quality": "pending human review",
            "reviewer": None,
            "notes": None,
        },
        "limitations": [
            "GPU memory is sampled at 0.5 s intervals for the whole device; other processes may contribute and short peaks may be missed.",
            "Human review has not been performed by this script.",
            "A successful decode is not evidence of lip-sync, face identity, or Arabic quality.",
        ],
    }
    report_path = args.report.resolve() if args.report else output.with_suffix(".report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"video": str(output), "report": str(report_path)}, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True, help="short WAV recording")
    parser.add_argument("--output", type=Path, required=True, help="new or empty output directory")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--prompt", default="A person speaking naturally to camera.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--rights-attested", action="store_true")
    parser.add_argument("--run", action="store_true", help="explicitly authorize one GPU generation")
    args = parser.parse_args()
    try:
        return asyncio.run(_run(args))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"GPU smoke test not completed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
