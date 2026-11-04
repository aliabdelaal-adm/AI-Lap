from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from studio_ai_lab.infinitetalk import load_manifest
from studio_ai_lab.preflight import run_preflight

COMMIT = load_manifest()["upstream"]["commit"]
SMI_OK = "RTX Test, 550.00, 24576\n"
SMI_HEADER = "| NVIDIA-SMI 550 Driver Version: 550.00 CUDA Version: 12.4 |"


def result(stdout: str = "", code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, stdout, "")


def probe_json(**overrides) -> str:
    import json

    probe = {
        "python": "3.10.13",
        "python_executable": "/opt/infinitetalk/venv/bin/python",
        "modules": { "torch": "2.4.1+cu121", "torchvision": "0.19.1+cu121",
                    "torchaudio": "2.4.1+cu121", "xformers": "0.0.28", "flash_attn": "2.7.4.post1",
                    "diffusers": "1", "transformers": "1", "librosa": "1", "decord": "1", "xfuser": "1"},
        "cuda_version": "12.1", "cuda_available": True, "torch_arch_list": ["sm_89"],
        "xformers_cuda_smoke": "pass", "flash_attn_cuda_smoke": "pass",
        "devices": [{"name": "RTX Test", "free": 1, "total": 2, "capability": [8, 9]}],
    }
    probe.update(overrides)
    return json.dumps(probe)


class PreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.env = {"INFINITETALK_ENGINE_DIR": str(self.root / "eng"), "INFINITETALK_PYTHON": sys.executable}

    def install_source_and_weights(self, with_weights: bool = True) -> None:
        src = self.root / "eng" / "src"
        src.mkdir(parents=True)
        (src / "generate_infinitetalk.py").write_text("")
        (src / ".pinned_commit").write_text(COMMIT)
        if not with_weights:
            return
        weights = self.root / "eng" / "weights"
        for entry in load_manifest()["weights"]:
            if entry.get("optional"):
                continue
            base = weights / entry["local_subdir"]
            for name in entry["required_files"]:
                (base / name).parent.mkdir(parents=True, exist_ok=True)
                (base / name).write_bytes(b"x")
            for name in entry["required_dirs"]:
                (base / name).mkdir(parents=True, exist_ok=True)

    def preflight(self, smi=SMI_OK, probe=None, **kwargs):
        def runner(command):
            if command[0] == "nvidia-smi":
                if smi is None:
                    raise FileNotFoundError("nvidia-smi")
                return result(SMI_HEADER if len(command) == 1 else smi)
            return result(probe if probe is not None else probe_json())

        return run_preflight(self.env, runner, data_dir=self.root / "data", **kwargs)

    def failing(self, report):
        return {(c["category"], c["name"]) for c in report["checks"] if c["status"] == "fail"}

    def test_missing_weights_is_distinct_from_resource_and_software(self) -> None:
        self.install_source_and_weights(with_weights=False)
        report = self.preflight()
        self.assertIn("weights", report["failed_categories"])
        self.assertNotIn("resources", report["failed_categories"])
        self.assertEqual(report["exit_code"] & 4, 4)

    def test_missing_gpu_is_a_resource_failure(self) -> None:
        self.install_source_and_weights()
        report = self.preflight(smi=None, probe_gpu=False)
        self.assertIn(("resources", "NVIDIA GPU/driver"), self.failing(report))
        self.assertEqual(report["exit_code"] & 1, 1)
        self.assertEqual(report["exit_code"] & 4, 0)

    def test_vram_threshold_is_a_resource_failure(self) -> None:
        self.install_source_and_weights()
        self.env["INFINITETALK_MIN_VRAM_GIB"] = "80"
        self.assertIn(("resources", "GPU 0 VRAM"), self.failing(self.preflight()))

    def test_no_threshold_means_info_not_a_sufficiency_claim(self) -> None:
        self.install_source_and_weights()
        vram = [c for c in self.preflight()["checks"] if c["name"] == "GPU 0 VRAM"][0]
        self.assertEqual(vram["status"], "info")

    def test_wrong_torch_and_cuda_are_software_failures(self) -> None:
        self.install_source_and_weights()
        probe = probe_json(cuda_available=False, cuda_version="11.8")
        report = self.preflight(probe=probe.replace("2.4.1+cu121", "2.5.0"))
        failing = self.failing(report)
        self.assertIn(("software", "torch"), failing)
        self.assertIn(("software", "torch sees CUDA"), failing)
        self.assertNotIn("weights", report["failed_categories"])

    def test_driver_older_than_torch_cuda_is_software_failure(self) -> None:
        self.install_source_and_weights()
        report = self.preflight(smi=SMI_OK)
        header = SMI_HEADER.replace("12.4", "11.8")

        def runner(command):
            if command[0] == "nvidia-smi":
                return result(header if len(command) == 1 else SMI_OK)
            return result(probe_json())

        report = run_preflight(self.env, runner, data_dir=self.root / "data")
        self.assertIn(("software", "driver supports torch CUDA"), self.failing(report))

    def test_fully_satisfied_environment_still_notes_it_proves_nothing(self) -> None:
        self.install_source_and_weights()
        report = self.preflight()
        ok_failures = [f for f in self.failing(report) if f[1] not in ("ffmpeg", "ffprobe")]
        self.assertEqual(ok_failures, [])
        self.assertIn("does not prove", report["note"])


if __name__ == "__main__":
    unittest.main()
