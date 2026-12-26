from __future__ import annotations

import io
import json
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
import zlib
from pathlib import Path

from fastapi.testclient import TestClient
from studio_ai_lab.app import create_app
from studio_ai_lab.config import Settings


def png(red: int, green: int, blue: int) -> bytes:
    """Tiny real PNG test input (not a user asset)."""
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))
    w, h = 320, 200
    rows = (b"\0" + bytes((red, green, blue))*w)*h
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", w,h,8,2,0,0,0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def wav(seconds: int = 2) -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes(bytes(32000*seconds))
    return stream.getvalue()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "FFmpeg and FFprobe are required for the integration test")
class LocalRenderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.headers = {"Authorization": "Bearer " + "a"*32}
        self.other = {"Authorization": "Bearer " + "b"*32}
        self.client = TestClient(create_app(Settings(
            data_dir=self.root, api_tokens={"test":"a"*32, "other":"b"*32})))
        self.addCleanup(self.client.close)

    def submit(self, model="local-ad", aspect="portrait", product=True, sound=None):
        files = {"image":("portrait.png", png(30,80,130),"image/png"),
                 "audio":("speech.wav", sound if sound is not None else wav(),"audio/wav")}
        if product:
            files["product_image"] = ("product.png", png(180,150,30), "image/png")
        result = self.client.post("/v1/jobs", headers=self.headers,
                                  data={"scene":"إعلان منتج", "model":model, "aspect":aspect},
                                  files=files)
        return result

    def test_real_mp4_two_photos_and_audio(self):
        response = self.submit()
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()["id"]
        job = self.client.get(f"/v1/jobs/{job_id}", headers=self.headers).json()
        self.assertEqual(job["status"], "succeeded", job)
        self.assertEqual(job["configuration"]["model"], "local-ad")
        output = self.client.get(job["output_url"], headers=self.headers)
        self.assertEqual(output.status_code, 200, output.text[:100] if output.status_code != 200 else "")
        path = self.root/"verification.mp4"
        path.write_bytes(output.content)
        probe = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams",
                     "-show_format","-of","json",str(path)]))
        streams = {s["codec_type"]:s for s in probe["streams"]}
        self.assertEqual(streams["video"]["codec_name"], "h264")
        self.assertEqual((streams["video"]["width"],streams["video"]["height"]),(720,1280))
        self.assertEqual(streams["audio"]["codec_name"], "aac")
        self.assertAlmostEqual(float(probe["format"]["duration"]),2.0,delta=.1)
        self.assertEqual(self.client.get(job["output_url"],headers=self.other).status_code,404)

    def test_single_image_square_and_invalid_media(self):
        result = self.submit(aspect="square", product=False)
        self.assertEqual(result.status_code,202)
        job = self.client.get(f"/v1/jobs/{result.json()['id']}",headers=self.headers).json()
        self.assertEqual(job["status"],"succeeded",job)
        response = self.submit(sound=b"RIFF"+b"\x00"*4+b"WAVE"+b"invalid")
        self.assertEqual(response.status_code,202)
        job = self.client.get(f"/v1/jobs/{response.json()['id']}",headers=self.headers).json()
        self.assertEqual(job["status"],"failed")
        self.assertIsNone(job["output_url"])

    def test_paid_provider_cannot_be_selected(self):
        self.assertEqual(self.submit(model="veo").status_code,422)
        self.assertEqual(self.submit(aspect="unknown").status_code,422)

    def test_health_labels_cpu_and_gpu_distinctly(self):
        health = self.client.get("/health").json()
        engines = {engine["id"]:engine for engine in health["engines"]}
        self.assertTrue(engines["local-ad"]["configured"])
        self.assertFalse(engines["local-ad"]["gpu_required"])
        self.assertTrue(engines["infinitetalk"]["gpu_required"])
        self.assertFalse(engines["infinitetalk"]["gpu_inference_verified"])
        self.assertTrue(all(not e["paid_api"] for e in engines.values()))
