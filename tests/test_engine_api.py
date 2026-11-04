from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any

import httpx

from studio_ai_lab.app import create_app
from studio_ai_lab.config import Settings
from studio_ai_lab.engine import EngineFailure
from studio_ai_lab.infinitetalk import InfiniteTalkEngine
from tests.test_infinitetalk_engine import (
    HAVE_FFMPEG,
    PNG,
    make_settings,
    make_wav_bytes,
)

TOKEN_A = "user-a-token-" + "a" * 32
TOKEN_B = "user-b-token-" + "b" * 32
WAV = make_wav_bytes()


def auth(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


class StubEngine:
    """Simulated engine: no process, no model."""

    capabilities = {"product_image": False}

    def __init__(self, behaviour: str = "ok", delay: float = 0.0) -> None:
        self.behaviour, self.delay = behaviour, delay
        self.running = self.peak = 0
        self.foreign: Path | None = None

    async def generate(self, config, inputs, output_dir) -> Path:
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            await asyncio.sleep(self.delay)
            if self.behaviour == "fail":
                raise EngineFailure("simulated engine failure")
            if self.behaviour == "foreign":
                return self.foreign  # type: ignore[return-value]
            if self.behaviour == "notmp4":
                path = output_dir / "x.txt"
            else:
                path = output_dir / "advertisement.mp4"
            path.write_bytes(b"stub")
            return path
        finally:
            self.running -= 1


class ApiEngineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def client(self, engine: Any, **settings_kwargs) -> httpx.AsyncClient:
        settings = Settings(
            data_dir=self.root / "data",
            api_tokens={"user-a": TOKEN_A, "user-b": TOKEN_B},
            max_active_jobs=5,
            **settings_kwargs,
        )
        app = create_app(settings, engine)
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        )

    async def submit(self, client, token=TOKEN_A, scene="OK", **extra):
        files = {
            "image": ("p.png", PNG, "image/png"),
            "audio": ("s.wav", WAV, "audio/wav"),
            **extra,
        }
        return await client.post(
            "/v1/jobs", headers=auth(token), data={"scene": scene}, files=files
        )

    async def status(self, client, job_id, token=TOKEN_A):
        return (await client.get(f"/v1/jobs/{job_id}", headers=auth(token))).json()

    async def test_success_only_after_valid_output_and_download_is_scoped(self) -> None:
        async with self.client(StubEngine()) as client:
            job_id = (await self.submit(client)).json()["id"]
            job = await self.status(client, job_id)
            self.assertEqual(job["status"], "succeeded")
            self.assertTrue((await client.get(job["output_url"], headers=auth(TOKEN_A))).is_success)
            other = await client.get(job["output_url"], headers=auth(TOKEN_B))
            self.assertEqual(other.status_code, 404)

    async def test_engine_failure_marks_failed_without_output(self) -> None:
        async with self.client(StubEngine("fail")) as client:
            job_id = (await self.submit(client)).json()["id"]
            job = await self.status(client, job_id)
            self.assertEqual(job["status"], "failed")
            self.assertIn("simulated engine failure", job["error"])
            self.assertIsNone(job["output_url"])

    async def test_non_mp4_output_is_not_success(self) -> None:
        async with self.client(StubEngine("notmp4")) as client:
            job_id = (await self.submit(client)).json()["id"]
            self.assertEqual((await self.status(client, job_id))["status"], "failed")

    async def test_output_inside_another_users_directory_is_rejected(self) -> None:
        engine = StubEngine("foreign")
        async with self.client(engine) as client:
            first = (await self.submit(client, TOKEN_B)).json()["id"]
            self.assertEqual((await self.status(client, first, TOKEN_B))["status"], "failed")
            victim = self.root / "data" / "users" / "other" / "secret.mp4"
            victim.parent.mkdir(parents=True)
            victim.write_bytes(b"victim")
            engine.foreign = victim
            job_id = (await self.submit(client)).json()["id"]
            job = await self.status(client, job_id)
            self.assertEqual(job["status"], "failed")
            self.assertTrue(victim.exists())

    async def test_product_image_rejected_when_engine_does_not_use_it(self) -> None:
        async with self.client(StubEngine()) as client:
            response = await self.submit(
                client, product_image=("prod.png", PNG, "image/png")
            )
            self.assertEqual(response.status_code, 422)
            self.assertEqual((await client.get("/v1/jobs", headers=auth(TOKEN_A))).json(), [])

    async def test_generation_concurrency_defaults_to_one(self) -> None:
        engine = StubEngine(delay=0.1)
        async with self.client(engine) as client:
            await asyncio.gather(
                self.submit(client, TOKEN_A), self.submit(client, TOKEN_B), self.submit(client, TOKEN_A)
            )
        self.assertEqual(engine.peak, 1)

    async def test_concurrency_is_configurable(self) -> None:
        engine = StubEngine(delay=0.1)
        async with self.client(engine, max_concurrent_generations=2) as client:
            await asyncio.gather(self.submit(client, TOKEN_A), self.submit(client, TOKEN_B))
        self.assertEqual(engine.peak, 2)

    async def test_health_exposes_capabilities_not_paths(self) -> None:
        async with self.client(StubEngine()) as client:
            body = (await client.get("/health")).json()
            self.assertFalse(body["capabilities"]["product_image"])
            self.assertNotIn(str(self.root), str(body))

    async def test_unready_infinitetalk_fails_job_honestly(self) -> None:
        settings = make_settings(self.root / "engine")
        engine = InfiniteTalkEngine(
            settings.__class__(**{**settings.__dict__, "infinitetalk_weights": self.root / "none"})
        )
        async with self.client(engine) as client:
            self.assertFalse((await client.get("/health")).json()["video_engine_ready"])
            job_id = (await self.submit(client)).json()["id"]
            job = await self.status(client, job_id)
            self.assertEqual(job["status"], "failed")
            self.assertIn("weights are missing", job["error"])
            self.assertEqual(job["configuration"]["engine_version"], engine.version)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe required")
    async def test_end_to_end_with_simulated_upstream_process(self) -> None:
        engine = InfiniteTalkEngine(make_settings(self.root / "engine"))
        async with self.client(engine) as client:
            ok = (await self.submit(client, scene="OK")).json()["id"]
            bad = (await self.submit(client, scene="CORRUPT")).json()["id"]
            good_job, bad_job = await self.status(client, ok), await self.status(client, bad)
            self.assertEqual(good_job["status"], "succeeded")
            self.assertEqual(bad_job["status"], "failed")
            self.assertIsNone(bad_job["output_url"])
            download = await client.get(good_job["output_url"], headers=auth(TOKEN_A))
            self.assertEqual(download.headers["content-type"], "video/mp4")
            self.assertGreater(len(download.content), 100)


if __name__ == "__main__":
    unittest.main()
