# InfiniteTalk integration

Pinned upstream: <https://github.com/MeiGen-AI/InfiniteTalk> commit `50aa0a94184315407a991ae804d9b58d6d311ba8` (2026-05-22). `git ls-remote` confirmed this was still `HEAD` on 2026-11-04. The pin lives in `studio_ai_lab/infinitetalk_manifest.json`; `InfiniteTalk-main.zip` in this repo is an archive of the same commit (its zip comment is the hash) and is a fallback source when GitHub is unreachable.

## How it works

`STUDIO_ENGINE=infinitetalk` makes `create_app` use `InfiniteTalkEngine` (`studio_ai_lab/infinitetalk.py`). Per job it:

1. creates a private temp directory inside the job's own output directory (`users/<sha256(user)>/outputs/<job>/infinitetalk-*`);
2. validates the uploaded audio with ffprobe, then converts it to a new mono, 16 kHz, signed 16-bit PCM WAV file. The original upload remains unchanged. Defaults cap the original at 100 MiB, duration at 40 seconds, and converted WAV at 32 MiB; change with `INFINITETALK_MAX_INPUT_AUDIO_BYTES`, `INFINITETALK_MAX_AUDIO_SECONDS`, and `INFINITETALK_MAX_WAV_BYTES`;
3. writes `input.json` in upstream's schema (`prompt`, `cond_video` = portrait, `cond_audio.person1` = converted WAV);
4. runs `<engine venv python> generate_infinitetalk.py ...` with `asyncio.create_subprocess_exec` (argument list, no shell), in its own process group, with a minimal environment (no `STUDIO_API_TOKENS`/`HF_TOKEN`; `HF_HUB_OFFLINE=1`);
5. on timeout or job cancellation sends SIGTERM then SIGKILL to the process group;
6. validates `result.mp4` with `ffprobe` (video stream, audio stream, duration > 0) and a full `ffmpeg` decode;
7. only then moves it to `advertisement.mp4`; the job becomes `succeeded` after the app also confirms the path lies in the job's output directory. The temp directory is always removed.

Failed runs keep a redacted log tail (16 KiB) in the server log and `data/engine_logs/<job>.log` (mode 0600); API error messages only carry the exit code.

Generation concurrency defaults to **1** (`STUDIO_MAX_CONCURRENT_GENERATIONS`); extra jobs stay `waiting` and can be cancelled. Jobs left running/waiting by a service restart are marked failed (single-process service).

## Flags passed to upstream (all exist in `generate_infinitetalk.py` at the pin)

`--ckpt_dir --wav2vec_dir --infinitetalk_dir --input_json --size --sample_steps --mode --motion_frame --audio_save_dir --save_file`, plus when set: `--base_seed` (user `seed`; if omitted upstream's own default 42 applies), `--num_persistent_param_in_dit 0` (`INFINITETALK_LOW_VRAM=1`, upstream's "very low VRAM" mode), `--use_teacache` (`INFINITETALK_USE_TEACACHE=1`), `--quant/--quant_dir` (`INFINITETALK_QUANT=fp8|int8` + `INFINITETALK_QUANT_FILE`). Single GPU, single speaker only.

## Integration limits

- **`scene`** is used as upstream's text `prompt`; no other effect.
- **`product_image` is not used.** The API rejects it (422) when this engine is active and the UI disables the field. Capabilities are exposed in `/health`.
- No progress percentage: upstream gives none, so `progress` stays `null`.
- Audio: WAV, MP3 and M4A accepted by the upload layer are decoded and converted to mono PCM16/16 kHz before reaching upstream. The M4A container/codec path has a real FFmpeg-encoded AAC `.m4a` fixture test; **actual customer-device M4A recordings and codec variants remain untested**. Corrupt/unsupported files fail without inference. The 40-second default mirrors upstream's default `--max_frame_num` of 1000 frames at 25 fps; it is a service cap, not an upstream minimum-resource claim.
- Arabic/Emirati lip-sync quality is unmeasured; the audio encoder is a *Chinese* wav2vec2.

## Environment variables

| Variable | Default |
|---|---|
| `STUDIO_ENGINE` | unset (no engine). Set `infinitetalk`. |
| `INFINITETALK_ENGINE_DIR` | `engines/infinitetalk` |
| `INFINITETALK_SOURCE_DIR` | `$ENGINE_DIR/src` |
| `INFINITETALK_PYTHON` | `$ENGINE_DIR/venv/bin/python` (separate from the web service) |
| `INFINITETALK_WEIGHTS_DIR` | `$ENGINE_DIR/weights` |
| `INFINITETALK_WAN_DIR` / `_WAV2VEC_DIR` / `_WEIGHTS` | `Wan2.1-I2V-14B-480P`, `chinese-wav2vec2-base`, `InfiniteTalk/single/infinitetalk.safetensors` under the weights dir |
| `INFINITETALK_SIZE` | `infinitetalk-480` (or `infinitetalk-720`) |
| `INFINITETALK_MODE` / `_SAMPLE_STEPS` / `_MOTION_FRAME` | `streaming` / `40` / `9` (upstream README values) |
| `INFINITETALK_TIMEOUT_SECONDS` | `3600` (our policy, not an upstream value) |
| `INFINITETALK_MAX_AUDIO_SECONDS` | `40` |
| `INFINITETALK_MAX_INPUT_AUDIO_BYTES` | `104857600` |
| `INFINITETALK_MAX_WAV_BYTES` | `33554432` |
| `INFINITETALK_CUDA_VISIBLE_DEVICES` | inherit |
| `INFINITETALK_MIN_VRAM_GIB`, `_MIN_RAM_GIB`, `_MIN_DISK_GIB` | unset: preflight reports measurements only |

## Weights (not in Git; none downloaded here)

`./.venv/bin/python -m studio_ai_lab.preflight` is the unified, no-download readiness command. It prints service/engine Python paths, source/weight paths, missing files, driver/GPU details, actual engine Python/Torch/CUDA/xformers/FlashAttention versions and small CUDA-kernel probes. It does not download weights or run video inference. `--verify-weight-hashes` explicitly reads the model files and can take a long time.

The weight tool defaults to metadata-only resolution, which records Hub revisions, reported file sizes and Hub-reported LFS SHA-256 values in `weights/hub-metadata.json` without fetching model blobs. `--yes` separately authorizes downloading; it records per-file local SHA-256, file size, immutable revisions and whether the local hash matched the Hub LFS SHA-256 in `download-receipt.json`. A locally calculated hash is a local integrity receipt, **not** a signed publisher checksum. A Hub LFS SHA-256 is metadata received from Hugging Face over HTTPS, compared when supplied; it is not an independent publisher signature. If unavailable it is marked unavailable, not trusted. Both downloads use the Hugging Face resumable cache.

The Wav2Vec2 path is not a substitute or an optional model: `generate_infinitetalk.py` calls `custom_init()`, which loads `Wav2Vec2Model.from_pretrained(..., local_files_only=True)` and `Wav2Vec2FeatureExtractor.from_pretrained(..., local_files_only=True)` from `--wav2vec_dir`. Upstream's README explicitly downloads the repository and then replaces `model.safetensors` with that file from `refs/pr/1`. This is the checkpoint the pinned upstream instructions prescribe; the exact rationale/contents of the community PR could not be independently inspected because Hugging Face DNS is unavailable. The downloader records the base repo commit and PR commit separately and records the PR file as the active override; it does not silently substitute another checkpoint.

| Component | Source | Size | Revision |
|---|---|---|---|
| Wan2.1-I2V-14B-480P (base) | `Wan-AI/Wan2.1-I2V-14B-480P` | unknown | unpinned |
| chinese-wav2vec2-base | `TencentGameMate/chinese-wav2vec2-base` (+ `model.safetensors` from `refs/pr/1`, as upstream says) | unknown | unpinned |
| InfiniteTalk single | `MeiGen-AI/InfiniteTalk` `single/infinitetalk.safetensors` | unknown | unpinned |
| fp8 quantised (optional `--include-quant`) | `quant_models/infinitetalk_single_fp8.{safetensors,json}` | unknown | unpinned |

Hugging Face was unreachable from the authoring environment, so sizes, checksums and revisions could **not** be verified. Record them (and pin revisions in the manifest) from the first real download. `refs/pr/1` is an unreviewed community revision.

## Licences and actual runtime components (separate; open items marked)

- Upstream code: Apache-2.0 (`LICENSE.txt` at the pin). The inference CLI imports `KPipeline` from the vendored `kokoro/` package at module import time, although the active local-file audio mode does not call Kokoro TTS or load its `Kokoro-82M`/voice weights. No separate Kokoro license/provenance file is included; whether the repository-wide Apache notice fully resolves that vendored code's upstream provenance needs legal/source review. If TTS is enabled later, its model and voice-weight terms are additional items.
- Active code path includes the InfiniteTalk CLI and Wan pipeline, audio preprocessing, `src/audio_analysis/wav2vec2.py`, and `wan/utils/multitalk_utils.py` (video/audio muxing). It also imports the vendored `kokoro` code. Gradio UI/TTS mode, scene detection, multi-speaker, quantization and optional acceleration paths are not enabled by this adapter.
- InfiniteTalk weights: upstream README says Apache-2.0; per-file card **unverified**.
- Wan2.1 base weights and chinese-wav2vec2-base: model-card terms **unverified**; commercial/hosted use blocked until reviewed.
- Runtime dependencies include PyTorch/torchvision/torchaudio, Transformers, Diffusers, xformers, FlashAttention, librosa, numpy, einops, soundfile, pyloudnorm, imageio/imageio-ffmpeg, FFmpeg, plus imported Kokoro/misaki dependencies. The exact transitive dependency license matrix is **not audited**. Gradio and Dashscope are in upstream's broad requirements but not used in this single-image/local-audio generation path. FFmpeg build licensing depends on the selected build.
- Customer media consent/publicity rights remain the operator's responsibility.

## GPU host: setup and first video

```bash
/usr/bin/git clone <this repo> && cd AI-Lap
/usr/bin/python3 -m venv .venv                         # service interpreter
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python scripts/fetch_infinitetalk_source.py # or --from-zip
INFINITETALK_BOOTSTRAP_PYTHON=/usr/bin/python3.10 \
  INFINITETALK_FFMPEG=/usr/bin/ffmpeg /usr/bin/bash scripts/setup_infinitetalk_env.sh
./engines/infinitetalk/venv/bin/python scripts/download_infinitetalk_weights.py # resolve metadata only
./engines/infinitetalk/venv/bin/python scripts/download_infinitetalk_weights.py --yes
./.venv/bin/python -m studio_ai_lab.preflight         # no model downloads or generation
./.venv/bin/python -m studio_ai_lab.preflight --verify-weight-hashes # optional full disk read
INFINITETALK_RUN_GPU_TESTS=1 \
INFINITETALK_TEST_IMAGE=/absolute/path/portrait.png \
INFINITETALK_TEST_AUDIO=/absolute/path/short-recording.wav \
INFINITETALK_TEST_OUTPUT=/absolute/path/new-output-dir \
  ./.venv/bin/python -m unittest tests.test_gpu_infinitetalk -v
export STUDIO_API_TOKENS="$(./.venv/bin/python -c 'import secrets,json; print(json.dumps({"me": secrets.token_urlsafe(32)}))')"
STUDIO_ENGINE=infinitetalk ./.venv/bin/python -m uvicorn studio_ai_lab.app:app --host 127.0.0.1 --port 8000
```

Service API token setup is independent from the model environment. The browser/UI or API sends an authorized image, audio and prompt to the service; the separate GPU smoke command above accepts only operator-selected image/WAV paths and requires an explicit rights attestation. Do not use the upstream examples as customer media until their rights are reviewed.

The pinned upstream install instructions say Python 3.10, PyTorch 2.4.1/torchvision 0.19.1/torchaudio 2.4.1 with CUDA 12.1, xformers 0.0.28 and FlashAttention 2.7.4.post1. These are historical upstream instructions, **not a blanket guarantee for current GPUs**. Preflight checks actual GPU compute capability against the installed PyTorch architecture list and probes xformers/FlashAttention CUDA kernels; passing these probes still requires a real generation. No minimum VRAM is documented. Setup does not auto-select newer CUDA/PyTorch versions because the pinned upstream code has not been validated with them. `engines/infinitetalk/Dockerfile` exists, but its image has **not been built or tested**.

## Evidence required before declaring production readiness

1. Preflight output (exit 0) and GPU smoke test pass on the target host; record GPU model, driver, torch/CUDA versions.
2. Downloaded file sizes/checksums and pinned revisions recorded in the manifest.
3. Measured peak VRAM, wall time per second of video, and failure rate on representative inputs (including Arabic/Emirati audio), with accepted-video cost.
4. Human review of lip-sync/identity quality; documented limits (colour shift beyond ~1 min per upstream).
5. Completed licence review of every item above, plus consent/retention policy.
6. Durable queue/worker, object storage, TLS/network controls, monitoring, and tested restart behaviour (current queue is in-process).
