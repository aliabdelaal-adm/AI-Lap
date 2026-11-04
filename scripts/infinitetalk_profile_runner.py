#!/usr/bin/env python3
"""Run the pinned upstream CLI with timing hooks for the opt-in GPU test."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from pathlib import Path


def main() -> int:
    source = Path(os.environ["INFINITETALK_UPSTREAM_SOURCE"]).resolve()
    report_path = Path(os.environ["INFINITETALK_PROFILE_PATH"]).resolve()
    entrypoint = source / "generate_infinitetalk.py"
    if sys.argv[1:2] == ["--"]:
        arguments = sys.argv[2:]
    else:
        arguments = sys.argv[1:]
    sys.path.insert(0, str(source))
    spec = importlib.util.spec_from_file_location("infinitetalk_upstream_cli", entrypoint)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load pinned upstream CLI")
    upstream = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(upstream)

    timing: dict[str, float] = {}
    original_pipeline = upstream.wan.InfiniteTalkPipeline

    class TimedPipeline:
        def __init__(self, *args, **kwargs):
            object.__setattr__(self, "inner", None)
            started = time.perf_counter()
            object.__setattr__(self, "inner", original_pipeline(*args, **kwargs))
            timing["pipeline_initialization_seconds"] = time.perf_counter() - started

        def __setattr__(self, name, value):
            setattr(self.inner, name, value)

        def __getattr__(self, name):
            attribute = getattr(self.inner, name)
            if name == "enable_vram_management":
                def timed_enable(*args, **kwargs):
                    started = time.perf_counter()
                    result = attribute(*args, **kwargs)
                    timing["vram_setup_seconds"] = time.perf_counter() - started
                    return result
                return timed_enable
            if name == "generate_infinitetalk":
                def timed_generate(*args, **kwargs):
                    started = time.perf_counter()
                    try:
                        return attribute(*args, **kwargs)
                    finally:
                        timing["model_generation_seconds"] = time.perf_counter() - started
                return timed_generate
            return attribute

    upstream.wan.InfiniteTalkPipeline = TimedPipeline
    original_audio_init = upstream.custom_init

    def timed_audio_init(*args, **kwargs):
        started = time.perf_counter()
        try:
            return original_audio_init(*args, **kwargs)
        finally:
            timing["audio_encoder_initialization_seconds"] = time.perf_counter() - started

    upstream.custom_init = timed_audio_init
    sys.argv = [str(entrypoint), *arguments]
    started = time.perf_counter()
    try:
        upstream.generate(upstream._parse_args())
    finally:
        timing["upstream_total_seconds"] = time.perf_counter() - started
        timing["timing_scope"] = (
            "pipeline/audio encoder initialization and generate_infinitetalk call are timed "
            "separately; upstream input preprocessing and final video muxing are included "
            "only in upstream_total_seconds."
        )
        report_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = report_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(timing, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, report_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
