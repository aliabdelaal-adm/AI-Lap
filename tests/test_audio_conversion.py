from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from studio_ai_lab.audio import AudioInputError, convert_to_upstream_wav
from tests.test_infinitetalk_engine import make_wav_bytes


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe"),
    "ffmpeg/ffprobe required",
)
class AudioConversionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    async def test_real_m4a_sample_converts_to_upstream_wav(self) -> None:
        source = self.root / "sample.m4a"
        process = subprocess.run(
            [
                shutil.which("ffmpeg") or "ffmpeg",
                "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                "sine=frequency=440:duration=1.2", "-c:a", "aac", "-b:a", "64k",
                str(source),
            ],
            capture_output=True,
            check=False,
        )
        self.assertEqual(process.returncode, 0, process.stderr.decode(errors="replace"))
        original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        destination = self.root / "converted" / "audio.wav"
        report = await convert_to_upstream_wav(
            source,
            destination,
            max_duration_seconds=2,
            max_input_bytes=1_000_000,
            max_output_bytes=1_000_000,
        )
        self.assertEqual(report["sample_rate"], 16000)
        self.assertEqual(report["channels"], 1)
        self.assertEqual(report["codec"], "pcm_s16le")
        self.assertGreater(report["duration_seconds"], 1.0)
        self.assertEqual(
            hashlib.sha256(source.read_bytes()).hexdigest(), original_hash
        )

    async def test_duration_and_input_size_limits(self) -> None:
        source = self.root / "source.wav"
        source.write_bytes(make_wav_bytes())
        with self.assertRaisesRegex(AudioInputError, "exceeds"):
            await convert_to_upstream_wav(
                source,
                self.root / "too-long.wav",
                max_duration_seconds=0.1,
                max_input_bytes=100_000,
                max_output_bytes=100_000,
            )
        with self.assertRaisesRegex(AudioInputError, "exceeds"):
            await convert_to_upstream_wav(
                source,
                self.root / "too-large.wav",
                max_duration_seconds=2,
                max_input_bytes=10,
                max_output_bytes=100_000,
            )

    async def test_unreadable_audio_is_rejected(self) -> None:
        source = self.root / "invalid.wav"
        source.write_bytes(b"not audio")
        with self.assertRaises(AudioInputError):
            await convert_to_upstream_wav(
                source,
                self.root / "converted.wav",
                max_duration_seconds=2,
                max_input_bytes=100_000,
                max_output_bytes=100_000,
            )
        self.assertFalse((self.root / "converted.wav").exists())


if __name__ == "__main__":
    unittest.main()
