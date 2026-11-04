from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import signal
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from studio_ai_lab.audio import AudioInputError, convert_to_upstream_wav
from studio_ai_lab.engine import EngineFailure, EngineUnavailable
from studio_ai_lab.mediacheck import OutputValidationError, validate_mp4

PACKAGE_DIR = Path(__file__).parent
MANIFEST_PATH = PACKAGE_DIR / "infinitetalk_manifest.json"
REPO_ROOT = PACKAGE_DIR.parent
DEFAULT_ENGINE_DIR = REPO_ROOT / "engines" / "infinitetalk"
SIZES = ("infinitetalk-480", "infinitetalk-720")
MODES = ("streaming", "clip")
QUANTS = ("fp8", "int8")
OUTPUT_NAME = "advertisement.mp4"
SENSITIVE_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|API_?KEY|CREDENTIAL", re.I)
PASSTHROUGH_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "LD_LIBRARY_PATH")


def load_manifest() -> dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _flag(env: Mapping[str, str], name: str) -> bool:
    return env.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _absolute_path(value: str | Path) -> Path:
    return Path(value).expanduser().resolve()


@dataclass(frozen=True)
class InfiniteTalkSettings:
    source_dir: Path
    python: Path
    wan_dir: Path
    wav2vec_dir: Path
    infinitetalk_weights: Path
    size: str = "infinitetalk-480"
    mode: str = "streaming"
    sample_steps: int = 40
    motion_frame: int = 9
    low_vram: bool = False
    use_teacache: bool = False
    quant: str | None = None
    quant_file: Path | None = None
    timeout_seconds: float = 3600.0
    max_audio_seconds: float = 40.0
    max_input_audio_bytes: int = 100 * 1024 * 1024
    max_converted_wav_bytes: int = 32 * 1024 * 1024
    cuda_visible_devices: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> InfiniteTalkSettings:
        env = os.environ if env is None else env
        engine_dir = _absolute_path(env.get("INFINITETALK_ENGINE_DIR", DEFAULT_ENGINE_DIR))
        weights = _absolute_path(env.get("INFINITETALK_WEIGHTS_DIR", engine_dir / "weights"))
        quant = env.get("INFINITETALK_QUANT") or None
        quant_file = env.get("INFINITETALK_QUANT_FILE") or None
        settings = cls(
            source_dir=_absolute_path(env.get("INFINITETALK_SOURCE_DIR", engine_dir / "src")),
            python=_absolute_path(
                env.get("INFINITETALK_PYTHON", engine_dir / "venv" / "bin" / "python")
            ),
            wan_dir=_absolute_path(
                env.get("INFINITETALK_WAN_DIR", weights / "Wan2.1-I2V-14B-480P")
            ),
            wav2vec_dir=_absolute_path(
                env.get("INFINITETALK_WAV2VEC_DIR", weights / "chinese-wav2vec2-base")
            ),
            infinitetalk_weights=_absolute_path(
                env.get(
                    "INFINITETALK_WEIGHTS",
                    weights / "InfiniteTalk" / "single" / "infinitetalk.safetensors",
                )
            ),
            size=env.get("INFINITETALK_SIZE", "infinitetalk-480"),
            mode=env.get("INFINITETALK_MODE", "streaming"),
            sample_steps=int(env.get("INFINITETALK_SAMPLE_STEPS", "40")),
            motion_frame=int(env.get("INFINITETALK_MOTION_FRAME", "9")),
            low_vram=_flag(env, "INFINITETALK_LOW_VRAM"),
            use_teacache=_flag(env, "INFINITETALK_USE_TEACACHE"),
            quant=quant,
            quant_file=_absolute_path(quant_file) if quant_file else None,
            timeout_seconds=float(env.get("INFINITETALK_TIMEOUT_SECONDS", "3600")),
            max_audio_seconds=float(env.get("INFINITETALK_MAX_AUDIO_SECONDS", "40")),
            max_input_audio_bytes=int(
                env.get("INFINITETALK_MAX_INPUT_AUDIO_BYTES", str(100 * 1024 * 1024))
            ),
            max_converted_wav_bytes=int(
                env.get("INFINITETALK_MAX_WAV_BYTES", str(32 * 1024 * 1024))
            ),
            cuda_visible_devices=env.get("INFINITETALK_CUDA_VISIBLE_DEVICES") or None,
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.size not in SIZES:
            raise ValueError(f"INFINITETALK_SIZE must be one of {SIZES}")
        if self.mode not in MODES:
            raise ValueError(f"INFINITETALK_MODE must be one of {MODES}")
        if self.quant is not None and self.quant not in QUANTS:
            raise ValueError(f"INFINITETALK_QUANT must be one of {QUANTS}")
        if (self.quant is None) != (self.quant_file is None):
            raise ValueError(
                "INFINITETALK_QUANT and INFINITETALK_QUANT_FILE must be set together"
            )
        if (
            self.sample_steps < 1
            or self.motion_frame < 1
            or self.timeout_seconds <= 0
            or self.max_audio_seconds <= 0
            or self.max_input_audio_bytes <= 0
            or self.max_converted_wav_bytes <= 0
        ):
            raise ValueError("Sampling, timeout, and audio limits must be positive")

    @property
    def entrypoint(self) -> Path:
        return self.source_dir / load_manifest()["upstream"]["entrypoint"]

    def required_paths(self) -> dict[str, Path]:
        paths = {
            "engine python": self.python,
            "upstream entrypoint": self.entrypoint,
            "Wan base weights": self.wan_dir,
            "wav2vec2 audio encoder": self.wav2vec_dir,
            "InfiniteTalk weights": self.infinitetalk_weights,
        }
        if self.quant_file is not None:
            paths["quantised weights"] = self.quant_file
            paths["quantised weights map"] = self.quant_file.with_suffix(".json")
        return paths


def build_input_json(prompt: str, image: Path, audio: Path) -> dict[str, Any]:
    """Schema of upstream examples/single_example_image.json."""
    return {
        "prompt": prompt,
        "cond_video": str(image),
        "cond_audio": {"person1": str(audio)},
    }


def build_command(
    settings: InfiniteTalkSettings,
    input_json: Path,
    save_base: Path,
    audio_save_dir: Path,
    seed: int | None,
) -> list[str]:
    command = [
        str(settings.python),
        str(settings.entrypoint),
        "--ckpt_dir", str(settings.wan_dir),
        "--wav2vec_dir", str(settings.wav2vec_dir),
        "--infinitetalk_dir", str(settings.infinitetalk_weights),
        "--input_json", str(input_json),
        "--size", settings.size,
        "--sample_steps", str(settings.sample_steps),
        "--mode", settings.mode,
        "--motion_frame", str(settings.motion_frame),
        "--audio_save_dir", str(audio_save_dir),
        "--save_file", str(save_base),
    ]
    if seed is not None:
        command += ["--base_seed", str(seed)]
    if settings.low_vram:
        command += ["--num_persistent_param_in_dit", "0"]
    if settings.use_teacache:
        command.append("--use_teacache")
    if settings.quant is not None and settings.quant_file is not None:
        command += ["--quant", settings.quant, "--quant_dir", str(settings.quant_file)]
    return command


def redact(text: str, environ: Mapping[str, str] | None = None) -> str:
    environ = os.environ if environ is None else environ
    secrets: set[str] = set()
    for name, value in environ.items():
        if not SENSITIVE_NAME.search(name) or not value:
            continue
        secrets.add(value)
        try:
            parsed = json.loads(value)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            secrets.update(v for v in parsed.values() if isinstance(v, str))
    for secret in sorted(secrets, key=len, reverse=True):
        if len(secret) >= 8:
            text = text.replace(secret, "[redacted]")
    text = re.sub(r"hf_[A-Za-z0-9]{20,}", "[redacted]", text)
    return re.sub(r"(?i)bearer\s+\S+", "Bearer [redacted]", text)


def engine_environment(
    settings: InfiniteTalkSettings, workdir: Path, environ: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Minimal environment: service secrets are never inherited by the engine."""
    environ = os.environ if environ is None else environ
    env = {name: environ[name] for name in PASSTHROUGH_ENV if name in environ}
    env.update(
        PYTHONUNBUFFERED="1",
        TMPDIR=str(workdir),
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
    )
    if settings.cuda_visible_devices is not None:
        env["CUDA_VISIBLE_DEVICES"] = settings.cuda_visible_devices
    elif "CUDA_VISIBLE_DEVICES" in environ:
        env["CUDA_VISIBLE_DEVICES"] = environ["CUDA_VISIBLE_DEVICES"]
    return env


class InfiniteTalkEngine:
    name = "infinitetalk"
    # Only features that reach the upstream command line are advertised.
    capabilities = {
        "portrait_image": True,
        "audio": True,
        "scene_as_text_prompt": True,
        "seed": True,
        "product_image": False,
        "progress": False,
    }

    def __init__(
        self,
        settings: InfiniteTalkSettings,
        log_dir: Path | None = None,
        validate_output=validate_mp4,
        terminate_grace_seconds: float = 10.0,
        profile: bool = False,
    ) -> None:
        self.settings = settings
        self.log_dir = log_dir
        self._validate_output = validate_output
        self._grace = terminate_grace_seconds
        self.profile = profile
        self.last_profile: dict[str, Any] = {}
        self.last_audio_info: dict[str, float | int | str] = {}
        self.version = load_manifest()["upstream"]["commit"]

    def missing_components(self) -> list[str]:
        return [
            label
            for label, path in self.settings.required_paths().items()
            if not path.exists()
        ]

    def readiness(self) -> dict[str, Any]:
        missing = self.missing_components()
        return {"ready": not missing, "missing": missing, "upstream_commit": self.version}

    async def generate(
        self,
        config: dict[str, Any],
        inputs: dict[str, Path],
        output_dir: Path,
    ) -> Path:
        missing = self.missing_components()
        if missing:
            raise EngineUnavailable(
                "InfiniteTalk is not installed or weights are missing: "
                + ", ".join(missing)
                + "; inference was not run."
            )
        output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        workdir = Path(tempfile.mkdtemp(prefix="infinitetalk-", dir=output_dir))
        try:
            os.chmod(workdir, 0o700)
            return await self._run(config, inputs, output_dir, workdir)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    async def _run(
        self,
        config: dict[str, Any],
        inputs: dict[str, Path],
        output_dir: Path,
        workdir: Path,
    ) -> Path:
        wav_audio = workdir / "input-16khz-mono.wav"
        try:
            self.last_audio_info = await convert_to_upstream_wav(
                inputs["audio"],
                wav_audio,
                max_duration_seconds=self.settings.max_audio_seconds,
                max_input_bytes=self.settings.max_input_audio_bytes,
                max_output_bytes=self.settings.max_converted_wav_bytes,
            )
        except AudioInputError as exc:
            raise EngineFailure(f"Audio input rejected: {exc}") from exc
        except asyncio.TimeoutError as exc:
            raise EngineFailure("Audio probing or conversion timed out") from exc
        input_json = workdir / "input.json"
        fd = os.open(input_json, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(
                build_input_json(config["scene"], inputs["image"], wav_audio),
                handle,
                ensure_ascii=False,
            )
        audio_dir = workdir / "audio"
        audio_dir.mkdir(mode=0o700)
        save_base = workdir / "result"
        command = build_command(
            self.settings, input_json, save_base, audio_dir, config.get("seed")
        )
        env = engine_environment(self.settings, workdir)
        profile_path = workdir / "profile.json"
        if self.profile:
            profile_runner = REPO_ROOT / "scripts" / "infinitetalk_profile_runner.py"
            command = [
                str(self.settings.python),
                str(profile_runner),
                "--",
                *command[2:],
            ]
            env["INFINITETALK_UPSTREAM_SOURCE"] = str(self.settings.source_dir)
            env["INFINITETALK_PROFILE_PATH"] = str(profile_path)
        log_path = workdir / "engine.log"
        with log_path.open("wb") as log:
            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=workdir,
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=log,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                await asyncio.wait_for(process.wait(), self.settings.timeout_seconds)
            except asyncio.TimeoutError:
                await self._terminate(process)
                raise EngineFailure(
                    f"InfiniteTalk timed out after {self.settings.timeout_seconds:g}s"
                ) from None
            except BaseException:
                await self._terminate(process)
                raise
        if process.returncode != 0:
            self._keep_log(log_path, config)
            raise EngineFailure(
                f"InfiniteTalk exited with code {process.returncode}; see the server log"
            )
        produced = save_base.with_suffix(".mp4")
        try:
            await self._validate_output(produced)
        except OutputValidationError as exc:
            self._keep_log(log_path, config)
            raise EngineFailure(f"InfiniteTalk output rejected: {exc}") from exc
        if self.profile:
            try:
                self.last_profile = json.loads(profile_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                self._keep_log(log_path, config)
                raise EngineFailure(
                    "GPU profile runner did not produce timing measurements"
                ) from exc
        final = output_dir / OUTPUT_NAME
        os.replace(produced, final)
        return final

    async def _terminate(self, process: asyncio.subprocess.Process) -> None:
        if process.returncode is not None:
            return
        for sig, wait in ((signal.SIGTERM, self._grace), (signal.SIGKILL, None)):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                return
            try:
                await asyncio.wait_for(asyncio.shield(process.wait()), wait)
                return
            except asyncio.TimeoutError:
                continue

    def _keep_log(self, log_path: Path, config: dict[str, Any]) -> None:
        try:
            raw = log_path.read_bytes()[-16_384:].decode(errors="replace")
        except OSError:
            return
        text = redact(raw)
        logging.getLogger("studio_ai_lab").error("InfiniteTalk log tail:\n%s", text)
        if self.log_dir is not None:
            self.log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            target = self.log_dir / f"{config.get('job_id', 'job')}.log"
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
