"""Readiness checks for the InfiniteTalk engine.

Failures are classified so they are not confused:
  resources - GPU/driver/VRAM/RAM/disk (bit 1)
  software  - toolchain/version incompatibility (bit 2)
  weights   - model files missing (bit 4)
The exit status is the OR of the failing categories.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from studio_ai_lab.infinitetalk import InfiniteTalkSettings, load_manifest

CATEGORY_BITS = {"resources": 1, "software": 2, "weights": 4}
TORCH_PROBE = r"""
import importlib, json, sys
out = {"modules": {}, "python": sys.version.split()[0], "python_executable": sys.executable}
for name in ("torch", "torchvision", "torchaudio", "xformers", "flash_attn", "diffusers", "transformers",
             "librosa", "decord", "xfuser"):
    try:
        module = importlib.import_module(name)
        out["modules"][name] = getattr(module, "__version__", "unknown")
    except Exception as exc:
        out["modules"][name] = None
        out.setdefault("errors", {})[name] = type(exc).__name__
try:
    import torch
    out["cuda_version"] = torch.version.cuda
    out["cuda_available"] = bool(torch.cuda.is_available())
    out["torch_arch_list"] = torch.cuda.get_arch_list()
    out["devices"] = []
    if out["cuda_available"]:
        for i in range(torch.cuda.device_count()):
            free, total = torch.cuda.mem_get_info(i)
            out["devices"].append({"name": torch.cuda.get_device_name(i),
                                   "free": free, "total": total,
                                   "capability": torch.cuda.get_device_capability(i)})
        try:
            import xformers.ops
            q = torch.randn((1, 8, 1, 64), device="cuda", dtype=torch.float16)
            xformers.ops.memory_efficient_attention(q, q, q)
            out["xformers_cuda_smoke"] = "pass"
        except Exception as exc:
            out["xformers_cuda_smoke"] = type(exc).__name__
        try:
            from flash_attn import flash_attn_func
            q = torch.randn((1, 8, 1, 64), device="cuda", dtype=torch.float16)
            flash_attn_func(q, q, q)
            out["flash_attn_cuda_smoke"] = "pass"
        except Exception as exc:
            out["flash_attn_cuda_smoke"] = type(exc).__name__
except Exception as exc:
    out["torch_error"] = type(exc).__name__
print(json.dumps(out))
"""


@dataclass
class Check:
    category: str
    name: str
    status: str  # pass | fail | info
    detail: str


Runner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    env = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "LANG", "LC_ALL", "LD_LIBRARY_PATH")
        if key in os.environ
    }
    return subprocess.run(
        command, capture_output=True, text=True, timeout=120, check=False, env=env
    )


def _gib(value: int | float) -> float:
    return round(value / 1024**3, 2)


def _meminfo_total() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    return None


def _threshold(env: dict[str, str], name: str) -> float | None:
    raw = env.get(name)
    return float(raw) if raw else None


def _limit_check(
    category: str, name: str, value_gib: float | None, minimum: float | None
) -> Check:
    if value_gib is None:
        return Check(category, name, "fail", "could not be measured")
    if minimum is None:
        return Check(
            category, name, "info",
            f"{value_gib} GiB measured; no minimum configured (none is documented upstream)",
        )
    if value_gib < minimum:
        return Check(category, name, "fail", f"{value_gib} GiB < required {minimum} GiB")
    return Check(category, name, "pass", f"{value_gib} GiB >= {minimum} GiB")


def _safe_probe_data(settings: InfiniteTalkSettings) -> dict[str, Any]:
    return {
        "web_python": sys.executable,
        "engine_python": str(settings.python),
        "source_dir": str(settings.source_dir),
        "entrypoint": str(settings.entrypoint),
        "wan_weights": str(settings.wan_dir),
        "wav2vec2_weights": str(settings.wav2vec_dir),
        "infinitetalk_weights": str(settings.infinitetalk_weights),
        "quantized_weights": str(settings.quant_file) if settings.quant_file else None,
        "weight_receipt": str(settings.wan_dir.parent / "download-receipt.json"),
    }


def check_weights(settings: InfiniteTalkSettings) -> list[Check]:
    checks = []
    manifest = load_manifest()
    roots = {
        "wan-i2v-14b-480p": settings.wan_dir,
        "chinese-wav2vec2-base": settings.wav2vec_dir,
    }
    for entry in manifest["weights"]:
        if entry["id"] in roots:
            root = roots[entry["id"]]
            expected = [root / f for f in entry["required_files"]] + [
                root / d for d in entry["required_dirs"]
            ]
        elif entry["id"] == "infinitetalk-single":
            expected = [settings.infinitetalk_weights]
        elif entry["id"] == "infinitetalk-single-fp8" and settings.quant_file:
            expected = [settings.quant_file, settings.quant_file.with_suffix(".json")]
        else:
            continue
        missing = [str(p) for p in expected if not p.exists()]
        empty = [str(p) for p in expected if p.is_file() and p.stat().st_size == 0]
        if missing or empty:
            checks.append(Check("weights", entry["id"], "fail",
                                f"missing: {missing}; empty: {empty}"))
        else:
            checks.append(Check("weights", entry["id"], "pass", "all required files present"))
    receipt = settings.wan_dir.parent / "download-receipt.json"
    if not receipt.is_file():
        checks.append(
            Check(
                "weights",
                "weight provenance receipt",
                "info",
                f"not found at {receipt}; revisions/checksums are not recorded",
            )
        )
    else:
        try:
            data = json.loads(receipt.read_text(encoding="utf-8"))
            files = data.get("files", [])
            if not files:
                checks.append(
                    Check("weights", "weight provenance receipt", "fail",
                          "receipt contains no downloaded file records")
                )
            else:
                missing = [
                    record.get("path", "<unknown>")
                    for record in files
                    if not Path(record.get("path", "")).is_file()
                ]
                size_mismatches = [
                    record.get("path", "<unknown>")
                    for record in files
                    if Path(record.get("path", "")).is_file()
                    and Path(record["path"]).stat().st_size != record.get("size_bytes")
                ]
                source_mismatches = [
                    record.get("path", "<unknown>")
                    for record in files
                    if record.get("source_hash_verified") is False
                ]
                errors = missing + size_mismatches + source_mismatches
                checks.append(
                    Check(
                        "weights",
                        "weight provenance receipt",
                        "fail" if errors else "pass",
                        (
                            f"mismatch or missing files: {errors}"
                            if errors
                            else f"{len(files)} file records, immutable revisions recorded; local SHA-256 values are receipts, not signatures"
                        ),
                    )
                )
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            checks.append(
                Check("weights", "weight provenance receipt", "fail",
                      f"receipt is unreadable ({type(exc).__name__})")
            )
    return checks


def verify_weight_hashes(settings: InfiniteTalkSettings) -> list[Check]:
    receipt_path = settings.wan_dir.parent / "download-receipt.json"
    if not receipt_path.is_file():
        return []
    try:
        records = json.loads(receipt_path.read_text(encoding="utf-8")).get("files", [])
    except (OSError, json.JSONDecodeError, TypeError):
        return []
    checks = []
    for record in records:
        path = Path(record.get("path", ""))
        if not path.is_file():
            checks.append(Check("weights", f"SHA-256 {path.name}", "fail", "file missing"))
            continue
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        actual = digest.hexdigest()
        trusted = record.get("source_lfs_sha256")
        status = "pass" if actual == record.get("local_sha256") and (not trusted or actual == trusted) else "fail"
        checks.append(
            Check(
                "weights",
                f"SHA-256 {path.name}",
                status,
                (
                    "local hash matches receipt"
                    + (" and Hub LFS SHA-256" if trusted else "; no Hub LFS SHA-256 available")
                    if status == "pass"
                    else "hash differs from receipt or Hub metadata"
                ),
            )
        )
    return checks


def check_software(
    settings: InfiniteTalkSettings, run: Runner, probe_gpu: bool
) -> tuple[list[Check], dict[str, Any] | None]:
    checks = []
    manifest = load_manifest()
    soft = manifest["software"]
    if not settings.entrypoint.is_file():
        checks.append(Check("software", "upstream source", "fail",
                            f"{settings.entrypoint} not found; run scripts/fetch_infinitetalk_source.py"))
    else:
        marker = settings.source_dir / ".pinned_commit"
        found = marker.read_text().strip() if marker.is_file() else None
        pinned = manifest["upstream"]["commit"]
        status = "pass" if found == pinned else "fail"
        checks.append(Check("software", "upstream commit", status,
                            f"found {found}, pinned {pinned}"))
    for tool in ("ffmpeg", "ffprobe"):
        path = shutil.which(tool)
        checks.append(Check("software", tool, "pass" if path else "fail",
                            path or "not on PATH (required by upstream and output validation)"))
    if not settings.python.is_file():
        checks.append(Check("software", "engine python", "fail",
                            f"{settings.python} not found; run scripts/setup_infinitetalk_env.sh"))
        return checks, None
    if not probe_gpu:
        return checks, None
    try:
        result = run([str(settings.python), "-c", TORCH_PROBE])
        probe = json.loads(result.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError, OSError, subprocess.SubprocessError):
        checks.append(Check("software", "engine python probe", "fail",
                            "probe did not return JSON; engine environment is broken"))
        return checks, None
    modules = probe["modules"]
    checks.append(
        Check(
            "software",
            "engine Python",
            "pass"
            if str(probe.get("python", "")).split(".")[:2]
            == soft["python"].split(".")[:2]
            else "fail",
            f"{probe.get('python')} at {probe.get('python_executable')}; upstream specifies {soft['python']}",
        )
    )
    for name, expected in (
        ("torch", soft["torch"]),
        ("torchvision", soft["torchvision"]),
        ("torchaudio", soft["torchaudio"]),
        ("xformers", soft["xformers"]),
        ("flash_attn", soft["flash_attn"]),
    ):
        found = modules.get(name)
        base = found.split("+")[0] if found else None
        status = "pass" if base == expected else "fail"
        checks.append(Check("software", name, status, f"found {found}, upstream pins {expected}"))
    for name in ("diffusers", "transformers", "librosa", "decord", "xfuser"):
        checks.append(Check("software", name, "pass" if modules.get(name) else "fail",
                            modules.get(name) or "not importable"))
    if probe.get("cuda_version") != soft["torch_cuda"]:
        checks.append(Check("software", "torch CUDA build", "fail",
                            f"found {probe.get('cuda_version')}, upstream README at the pinned commit specifies {soft['torch_cuda']}; do not assume this build supports every GPU generation"))
    if not probe.get("cuda_available"):
        checks.append(Check("software", "torch sees CUDA", "fail",
                            "torch.cuda.is_available() is False (driver/runtime mismatch or no GPU)"))
    for device in probe.get("devices", []):
        major, minor = device.get("capability", (0, 0))
        arch = f"sm_{major}{minor}"
        supported_arches = probe.get("torch_arch_list", [])
        checks.append(
            Check(
                "software",
                f"PyTorch architecture {device.get('name')}",
                "pass" if arch in supported_arches else "fail",
                f"compute capability {major}.{minor} ({arch}); torch arch list {supported_arches}",
            )
        )
        for module, key in (
            ("xformers", "xformers_cuda_smoke"),
            ("flash_attn", "flash_attn_cuda_smoke"),
        ):
            result = probe.get(key)
            checks.append(
                Check(
                    "software",
                    f"{module} CUDA kernel {device.get('name')}",
                    "pass" if result == "pass" else "fail",
                    "small CUDA operator probe succeeded"
                    if result == "pass"
                    else f"operator probe failed: {result or 'not run'}",
                )
            )
    if any(
        int(device.get("capability", (0, 0))[0]) >= 10
        for device in probe.get("devices", [])
    ):
        checks.append(
            Check(
                "software",
                "new GPU generation compatibility",
                "info",
                "the upstream README pins torch 2.4.1/CUDA 12.1; passing import/operator probes do not establish end-to-end support on a new architecture. A real GPU generation is still required.",
            )
        )
    return checks, probe


def check_resources(
    settings: InfiniteTalkSettings, env: dict[str, str], run: Runner, data_dir: Path
) -> tuple[list[Check], str | None]:
    checks = []
    driver_cuda = None
    try:
        smi = run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                   "--format=csv,noheader,nounits"])
        header = run(["nvidia-smi"]).stdout
    except (OSError, subprocess.SubprocessError):
        smi, header = None, ""
    if smi is None or smi.returncode != 0 or not smi.stdout.strip():
        checks.append(Check("resources", "NVIDIA GPU/driver", "fail",
                            "nvidia-smi unavailable or reported no GPU"))
    else:
        match = re.search(r"CUDA Version:\s*([0-9.]+)", header)
        driver_cuda = match.group(1) if match else None
        min_vram = _threshold(env, "INFINITETALK_MIN_VRAM_GIB")
        for index, line in enumerate(smi.stdout.strip().splitlines()):
            name, driver, mem_mib = [part.strip() for part in line.split(",")]
            checks.append(Check("resources", f"GPU {index}", "info",
                                f"{name}, driver {driver}, driver CUDA {driver_cuda}"))
            checks.append(_limit_check("resources", f"GPU {index} VRAM",
                                       _gib(float(mem_mib) * 1024**2), min_vram))
    checks.append(_limit_check("resources", "system RAM",
                               _gib(_meminfo_total()) if _meminfo_total() else None,
                               _threshold(env, "INFINITETALK_MIN_RAM_GIB")))
    data_dir.mkdir(parents=True, exist_ok=True)
    checks.append(_limit_check("resources", "free disk (data dir)",
                               _gib(shutil.disk_usage(data_dir).free),
                               _threshold(env, "INFINITETALK_MIN_DISK_GIB")))
    return checks, driver_cuda


def run_preflight(
    env: dict[str, str] | None = None,
    run: Runner = _run,
    probe_gpu: bool = True,
    data_dir: Path | None = None,
    verify_hashes: bool = False,
) -> dict[str, Any]:
    env = dict(os.environ) if env is None else env
    settings = InfiniteTalkSettings.from_env(env)
    data_dir = data_dir or Path(env.get("STUDIO_DATA_DIR", "./data"))
    resources, driver_cuda = check_resources(settings, env, run, data_dir)
    software, probe = check_software(settings, run, probe_gpu)
    if probe and driver_cuda:
        needed = tuple(int(x) for x in load_manifest()["software"]["torch_cuda"].split("."))
        have = tuple(int(x) for x in driver_cuda.split("."))
        software.append(Check("software", "driver supports torch CUDA",
                              "pass" if have >= needed else "fail",
                              f"driver CUDA {driver_cuda}, torch built for {needed[0]}.{needed[1]}"))
    checks = resources + software + check_weights(settings)
    if verify_hashes:
        checks += verify_weight_hashes(settings)
    failing = {c.category for c in checks if c.status == "fail"}
    return {
        "ok": not failing,
        "failed_categories": sorted(failing),
        "exit_code": sum(CATEGORY_BITS[c] for c in failing),
        "paths": _safe_probe_data(settings),
        "software_probe": probe,
        "checks": [asdict(c) for c in checks],
        "note": "Passing preflight does not prove generation works; run the GPU smoke test.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--skip-gpu-probe", action="store_true",
                        help="do not start the engine Python to inspect torch/CUDA")
    parser.add_argument(
        "--verify-weight-hashes",
        action="store_true",
        help="read every downloaded model file and compare SHA-256 receipts; can take a long time",
    )
    args = parser.parse_args(argv)
    report = run_preflight(
        probe_gpu=not args.skip_gpu_probe,
        verify_hashes=args.verify_weight_hashes,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for check in report["checks"]:
            print(f"[{check['status'].upper():4}] {check['category']:9} {check['name']}: {check['detail']}")
        print("OK" if report["ok"] else "FAILED: " + ", ".join(report["failed_categories"]))
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
