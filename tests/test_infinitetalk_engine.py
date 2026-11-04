from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
import sys
import tempfile
import textwrap
import unittest
import wave
from pathlib import Path

from studio_ai_lab.engine import EngineFailure, EngineUnavailable
from studio_ai_lab.infinitetalk import (
    InfiniteTalkEngine,
    InfiniteTalkSettings,
    build_command,
    build_input_json,
    engine_environment,
    load_manifest,
    redact,
)
from studio_ai_lab.mediacheck import OutputValidationError, validate_mp4

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

# SIMULATED upstream: a stand-in for generate_infinitetalk.py that validates the
# command line/input schema and then behaves according to the prompt. It runs no
# model, so these tests prove plumbing only, not video quality.
FAKE_UPSTREAM = textwrap.dedent(
    r"""
    import argparse, json, os, subprocess, sys, time
    p = argparse.ArgumentParser()
    for name in ("ckpt_dir", "wav2vec_dir", "infinitetalk_dir", "input_json",
                 "size", "sample_steps", "mode", "motion_frame",
                 "audio_save_dir", "save_file", "base_seed",
                 "num_persistent_param_in_dit"):
        p.add_argument("--" + name)
    p.add_argument("--use_teacache", action="store_true")
    a = p.parse_args()
    data = json.load(open(a.input_json, encoding="utf-8"))
    assert set(data) == {"prompt", "cond_video", "cond_audio"}, data
    assert os.path.isfile(data["cond_video"]) and os.path.isfile(data["cond_audio"]["person1"])
    assert os.path.isdir(a.ckpt_dir) and os.path.isdir(a.wav2vec_dir)
    assert "STUDIO_API_TOKENS" not in os.environ
    open(os.path.join(os.path.dirname(os.path.dirname(a.save_file)), "pid"), "w").write(str(os.getpid()))
    prompt = data["prompt"]
    out = a.save_file + ".mp4"
    if prompt == "FAIL":
        print("boom secret-value-1234567890", file=sys.stderr)
        sys.exit(3)
    if prompt == "HANG":
        time.sleep(60)
    if prompt == "NOFILE":
        sys.exit(0)
    if prompt == "CORRUPT":
        open(out, "wb").write(b"not a video" * 100)
        sys.exit(0)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=64x64:rate=25"]
    if prompt != "NOAUDIO":
        cmd += ["-f", "lavfi", "-i", "sine=duration=1", "-shortest"]
    subprocess.run(cmd + ["-pix_fmt", "yuv420p", out], check=True)
    """
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24


def make_wav_bytes(duration: float = 1.0) -> bytes:
    import math
    import struct

    rate = 16000
    samples = [
        struct.pack("<h", int(4000 * math.sin(2 * math.pi * 440 * i / rate)))
        for i in range(int(rate * duration))
    ]
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(rate)
        target.writeframes(b"".join(samples))
    return buffer.getvalue()


def create_wav(path: Path, duration: float = 1.0) -> None:
    path.write_bytes(make_wav_bytes(duration))


def make_settings(root: Path, **overrides) -> InfiniteTalkSettings:
    src = root / "src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "generate_infinitetalk.py").write_text(FAKE_UPSTREAM)
    wan, w2v = root / "wan", root / "w2v"
    wan.mkdir(exist_ok=True)
    w2v.mkdir(exist_ok=True)
    weights = root / "infinitetalk.safetensors"
    weights.write_bytes(b"x")
    values = dict(
        source_dir=src,
        python=Path(sys.executable),
        wan_dir=wan,
        wav2vec_dir=w2v,
        infinitetalk_weights=weights,
        timeout_seconds=60,
    )
    values.update(overrides)
    return InfiniteTalkSettings(**values)


class EngineTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.image = self.root / "face.png"
        self.audio = self.root / "voice.wav"
        self.image.write_bytes(PNG)
        create_wav(self.audio)
        self.out = self.root / "out"

    def engine(self, **overrides) -> InfiniteTalkEngine:
        return InfiniteTalkEngine(
            make_settings(self.root, **overrides),
            log_dir=self.root / "logs",
            terminate_grace_seconds=2,
        )

    async def run_engine(self, engine: InfiniteTalkEngine, prompt: str, seed=None):
        return await engine.generate(
            {"scene": prompt, "seed": seed, "job_id": "job1"},
            {"image": self.image, "audio": self.audio},
            self.out,
        )

    def assert_workdir_removed(self) -> None:
        leftovers = [p for p in self.out.iterdir() if p.is_dir()]
        self.assertEqual(leftovers, [])


class CommandTests(unittest.TestCase):
    def test_command_uses_documented_upstream_flags(self) -> None:
        settings = make_settings(Path(tempfile.mkdtemp()), low_vram=True, use_teacache=True)
        command = build_command(settings, Path("/w/in.json"), Path("/w/result"), Path("/w/a"), 7)
        self.assertEqual(command[0], str(settings.python))
        self.assertTrue(command[1].endswith("generate_infinitetalk.py"))
        pairs = dict(zip(command[2::2], command[3::2]))
        self.assertEqual(pairs["--input_json"], "/w/in.json")
        self.assertEqual(pairs["--save_file"], "/w/result")
        self.assertEqual(pairs["--base_seed"], "7")
        self.assertEqual(pairs["--num_persistent_param_in_dit"], "0")
        self.assertEqual(pairs["--size"], "infinitetalk-480")
        self.assertEqual(pairs["--mode"], "streaming")
        self.assertIn("--use_teacache", command)
        self.assertNotIn("--quant", command)

    def test_defaults_omit_optional_flags(self) -> None:
        settings = make_settings(Path(tempfile.mkdtemp()))
        command = build_command(settings, Path("i"), Path("s"), Path("a"), None)
        for flag in ("--base_seed", "--num_persistent_param_in_dit", "--use_teacache"):
            self.assertNotIn(flag, command)

    def test_quant_requires_both_settings(self) -> None:
        with self.assertRaises(ValueError):
            InfiniteTalkSettings.from_env({"INFINITETALK_QUANT": "fp8"})
        settings = InfiniteTalkSettings.from_env(
            {"INFINITETALK_QUANT": "fp8", "INFINITETALK_QUANT_FILE": "/q/m.safetensors"}
        )
        command = build_command(settings, Path("i"), Path("s"), Path("a"), None)
        self.assertEqual(command[command.index("--quant") + 1], "fp8")
        self.assertIn("/q/m.safetensors", command)

    def test_invalid_size_rejected(self) -> None:
        with self.assertRaises(ValueError):
            InfiniteTalkSettings.from_env({"INFINITETALK_SIZE": "4k"})

    def test_input_json_matches_upstream_schema(self) -> None:
        data = build_input_json("مشهد", Path("/i.png"), Path("/a.wav"))
        self.assertEqual(
            data,
            {"prompt": "مشهد", "cond_video": "/i.png", "cond_audio": {"person1": "/a.wav"}},
        )

    def test_environment_does_not_leak_service_secrets(self) -> None:
        settings = make_settings(Path(tempfile.mkdtemp()))
        env = engine_environment(
            settings,
            Path("/w"),
            {"PATH": "/bin", "STUDIO_API_TOKENS": "{}", "HF_TOKEN": "hf_x", "HOME": "/h"},
        )
        self.assertEqual(env["PATH"], "/bin")
        self.assertNotIn("STUDIO_API_TOKENS", env)
        self.assertNotIn("HF_TOKEN", env)

    def test_redaction(self) -> None:
        env = {"STUDIO_API_TOKENS": json.dumps({"u": "supersecrettoken123"})}
        text = redact("x supersecrettoken123 Bearer abc.def hf_" + "a" * 30, env)
        self.assertNotIn("supersecrettoken123", text)
        self.assertNotIn("abc.def", text)
        self.assertNotIn("hf_" + "a" * 30, text)

    def test_manifest_pins_commit(self) -> None:
        self.assertRegex(load_manifest()["upstream"]["commit"], r"^[0-9a-f]{40}$")


class EngineProcessTests(EngineTestCase):
    async def test_missing_weights_detected_without_spawning(self) -> None:
        engine = self.engine(infinitetalk_weights=self.root / "absent.safetensors")
        self.assertFalse(engine.readiness()["ready"])
        with self.assertRaises(EngineUnavailable) as caught:
            await self.run_engine(engine, "OK")
        self.assertIn("InfiniteTalk weights", str(caught.exception))
        self.assertFalse(self.out.exists())

    async def test_process_failure_is_reported_and_log_redacted(self) -> None:
        os.environ["TEST_SECRET_TOKEN"] = "secret-value-1234567890"
        self.addCleanup(os.environ.pop, "TEST_SECRET_TOKEN", None)
        with self.assertRaises(EngineFailure) as caught:
            await self.run_engine(self.engine(), "FAIL")
        self.assertIn("code 3", str(caught.exception))
        self.assertNotIn("secret-value", str(caught.exception))
        log = (self.root / "logs" / "job1.log").read_text()
        self.assertIn("boom", log)
        self.assertNotIn("secret-value-1234567890", log)
        self.assert_workdir_removed()

    async def test_timeout_kills_process_and_cleans_up(self) -> None:
        with self.assertRaises(EngineFailure) as caught:
            await self.run_engine(self.engine(timeout_seconds=1.5), "HANG")
        self.assertIn("timed out", str(caught.exception))
        self.assert_process_dead()
        self.assert_workdir_removed()

    async def test_cancellation_kills_process_and_cleans_up(self) -> None:
        task = asyncio.create_task(self.run_engine(self.engine(), "HANG"))
        for _ in range(100):
            await asyncio.sleep(0.1)
            if (self.out / "pid").exists() and (self.out / "pid").read_text():
                break
        await asyncio.sleep(0.2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assert_process_dead()
        self.assert_workdir_removed()

    def assert_process_dead(self) -> None:
        pid = int((self.out / "pid").read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    async def test_missing_output_file_is_rejected(self) -> None:
        with self.assertRaises(EngineFailure) as caught:
            await self.run_engine(self.engine(), "NOFILE")
        self.assertIn("rejected", str(caught.exception))
        self.assertFalse((self.out / "advertisement.mp4").exists())

    async def test_corrupt_output_is_rejected(self) -> None:
        engine = self.engine()
        with self.assertRaises(EngineFailure):
            await self.run_engine(engine, "CORRUPT")
        self.assertFalse((self.out / "advertisement.mp4").exists())

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe required")
    async def test_video_without_audio_is_rejected(self) -> None:
        with self.assertRaises(EngineFailure) as caught:
            await self.run_engine(self.engine(), "NOAUDIO")
        self.assertIn("audio", str(caught.exception))

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe required")
    async def test_valid_output_is_accepted_and_seed_is_passed(self) -> None:
        output = await self.run_engine(self.engine(), "OK", seed=5)
        self.assertEqual(output, self.out / "advertisement.mp4")
        info = await validate_mp4(output)
        self.assertGreater(info["duration"], 0)
        self.assert_workdir_removed()


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe required")
class ValidatorTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_and_empty_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(OutputValidationError):
                await validate_mp4(Path(tmp) / "none.mp4")
            empty = Path(tmp) / "empty.mp4"
            empty.touch()
            with self.assertRaises(OutputValidationError):
                await validate_mp4(empty)

    async def test_truncated_file_fails_decode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.mp4"
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=2:size=64x64:rate=25",
                "-f", "lavfi", "-i", "sine=duration=2", "-shortest", "-pix_fmt", "yuv420p", str(good),
            )
            await proc.wait()
            data = good.read_bytes()
            bad = Path(tmp) / "bad.mp4"
            bad.write_bytes(data[: len(data) // 2])
            await validate_mp4(good)
            with self.assertRaises(OutputValidationError):
                await validate_mp4(bad)


if __name__ == "__main__":
    unittest.main()
