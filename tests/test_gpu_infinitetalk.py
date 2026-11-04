"""Opt-in real GPU test; caller must supply rights-cleared files and destination.

INFINITETALK_RUN_GPU_TESTS=1 \
INFINITETALK_TEST_IMAGE=/absolute/path/portrait.png \
INFINITETALK_TEST_AUDIO=/absolute/path/short-recording.wav \
INFINITETALK_TEST_OUTPUT=/absolute/path/new-output-dir \
./.venv/bin/python -m unittest tests.test_gpu_infinitetalk -v

The test never falls back to upstream samples and never downloads weights.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENABLED = (
    os.environ.get("INFINITETALK_RUN_GPU_TESTS") == "1"
    and all(
        os.environ.get(name)
        for name in (
            "INFINITETALK_TEST_IMAGE",
            "INFINITETALK_TEST_AUDIO",
            "INFINITETALK_TEST_OUTPUT",
        )
    )
)


@unittest.skipUnless(
    ENABLED,
    "requires explicit image/audio/output paths and INFINITETALK_RUN_GPU_TESTS=1",
)
class GpuSmokeTest(unittest.TestCase):
    def test_generates_and_records_one_real_video(self) -> None:
        image = Path(os.environ["INFINITETALK_TEST_IMAGE"]).resolve(strict=True)
        audio = Path(os.environ["INFINITETALK_TEST_AUDIO"]).resolve(strict=True)
        output = Path(os.environ["INFINITETALK_TEST_OUTPUT"]).resolve()
        command = [
            sys.executable,
            str(ROOT / "scripts" / "run_infinitetalk_gpu_smoke.py"),
            "--image", str(image),
            "--audio", str(audio),
            "--output", str(output),
            "--rights-attested",
            "--run",
        ]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report_path = output / "advertisement.report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertTrue(Path(report["output_video"]).is_file())
        self.assertGreater(report["output_validation"]["duration"], 0)
        self.assertIn("model_generation_seconds", report["timings"])


if __name__ == "__main__":
    unittest.main()
