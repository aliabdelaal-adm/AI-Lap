from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "download_infinitetalk_weights.py"
SPEC = importlib.util.spec_from_file_location("weight_downloader", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
downloader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(downloader)


class WeightProvenanceTests(unittest.TestCase):
    def test_wav2vec_base_and_pr_override_are_separate_revisions(self) -> None:
        requests = downloader._requests(include_quant=False)
        wav_requests = [
            request
            for request in requests
            if request["repo_id"] == "TencentGameMate/chinese-wav2vec2-base"
        ]
        self.assertEqual(len(wav_requests), 2)
        base = next(request for request in wav_requests if request["requested_ref"] is None)
        override = next(
            request for request in wav_requests if request["requested_ref"] == "refs/pr/1"
        )
        self.assertTrue(base["download_all"])
        self.assertEqual(override["files"], {"model.safetensors"})

    def test_local_sha256_is_standard_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "weights.bin"
            path.write_bytes(b"test")
            self.assertEqual(
                downloader._sha256(path),
                "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
            )

    def test_hub_lfs_hash_is_distinguished_from_local_hash(self) -> None:
        info = SimpleNamespace(
            siblings=[
                SimpleNamespace(
                    rfilename="model.safetensors",
                    size=12,
                    lfs=SimpleNamespace(oid="sha256:" + "a" * 64),
                ),
                SimpleNamespace(rfilename="config.json", size=3, lfs=None),
            ]
        )
        files = downloader._files(info)
        self.assertEqual(files["model.safetensors"]["source_lfs_sha256"], "a" * 64)
        self.assertIsNone(files["config.json"]["source_lfs_sha256"])


if __name__ == "__main__":
    unittest.main()
