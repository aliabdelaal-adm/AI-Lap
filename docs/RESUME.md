# Resume guide — InfiniteTalk on an NVIDIA GPU host

State saved: 2026-11-04. Read this first, then [infinitetalk.md](infinitetalk.md).

## Honest status

| Item | Status |
|---|---|
| Adapter, subprocess isolation, audio conversion, timeout/cancel, output validation, preflight, weight/source tools | Implemented |
| Non-GPU tests | 52 run, all passed, 1 skipped (opt-in GPU test). Run on Python 3.12.3. The upstream process is **simulated**; M4A tested only with a locally FFmpeg-encoded AAC fixture, not real device recordings |
| Real video generation | **NOT tested.** No GPU, no `nvidia-smi`, no first video exists |
| Model weights | **NOT downloaded** |
| Source checkout (`engines/infinitetalk/src`) | **NOT fetched** (a pinned archive `InfiniteTalk-main.zip` is in Git) |
| Engine venv (Python 3.10) | **NOT created** |
| Dockerfile (`engines/infinitetalk/Dockerfile`) | Written, **never built or tested** |
| Preflight in authoring env | Exit 7: no GPU/driver, no source, no engine Python, no weights |
| Hugging Face | Unreachable from the authoring env (DNS), so weight revisions, sizes, SHA-256 are **unverified/unrecorded** |
| Lip-sync, face stability, Arabic quality, VRAM, speed | **Unmeasured** |
| Licences (Wan2.1, chinese-wav2vec2-base, InfiniteTalk weights, Kokoro code, transitive deps) | **Unresolved** — see `rights.md` |

## Pinned references

- Upstream: `MeiGen-AI/InfiniteTalk` commit `50aa0a94184315407a991ae804d9b58d6d311ba8` (verified; manifest: `studio_ai_lab/infinitetalk_manifest.json`).
- Engine stack as documented by upstream at that commit (**not verified to work on any given GPU; not installed here**): Python 3.10, torch 2.4.1, torchvision 0.19.1, torchaudio 2.4.1 (CUDA 12.1 wheels), xformers 0.0.28, flash_attn 2.7.4.post1. `engines/infinitetalk/constraints-upstream-cu121.txt` keeps the broad upstream requirements from changing torch/xformers. Newer GPUs (e.g. Blackwell) may need other builds — decide after preflight, don't assume.
- Web service pins: `requirements.txt` (fastapi 0.115.12, uvicorn 0.34.0, python-multipart 0.0.30), `requirements-dev.txt` (httpx 0.28.1).
- Weights (all **revision: unpinned / sizes unknown / hashes unknown** until first metadata run): `Wan-AI/Wan2.1-I2V-14B-480P`; `TencentGameMate/chinese-wav2vec2-base` plus `model.safetensors` from `refs/pr/1` (upstream's instruction; PR contents and rationale not verifiable here); `MeiGen-AI/InfiniteTalk` `single/infinitetalk.safetensors`; optional fp8 quant files.

## Config

Copy `.env.example` (no real secrets inside) and export it. Web interpreter: `./.venv/bin/python`; engine interpreter: `./engines/infinitetalk/venv/bin/python` (separate). Paths default under `engines/infinitetalk/`; `src/`, `venv/`, `weights/`, `data/`, `.env` are git-ignored.

## Resume commands (Linux + NVIDIA GPU)

```bash
git clone https://github.com/aliabdelaal-adm/AI-Lap && cd AI-Lap
/usr/bin/python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements-dev.txt
./.venv/bin/python -m unittest discover -s tests -t . -v     # expect OK (skipped=1)

./.venv/bin/python scripts/fetch_infinitetalk_source.py       # or add --from-zip
INFINITETALK_BOOTSTRAP_PYTHON=/usr/bin/python3.10 INFINITETALK_FFMPEG=/usr/bin/ffmpeg \
  /usr/bin/bash scripts/setup_infinitetalk_env.sh             # large downloads

./engines/infinitetalk/venv/bin/python scripts/download_infinitetalk_weights.py        # metadata only
# Review sizes/revisions/licences, then (very large download):
./engines/infinitetalk/venv/bin/python scripts/download_infinitetalk_weights.py --yes

./.venv/bin/python -m studio_ai_lab.preflight                 # exit 0 required
INFINITETALK_RUN_GPU_TESTS=1 INFINITETALK_TEST_IMAGE=/abs/portrait.png \
INFINITETALK_TEST_AUDIO=/abs/short.wav INFINITETALK_TEST_OUTPUT=/abs/new-dir \
  ./.venv/bin/python -m unittest tests.test_gpu_infinitetalk -v
# or: ./.venv/bin/python scripts/run_infinitetalk_gpu_smoke.py --image ... --audio ... --output ... --rights-attested --run
```

Use only image/audio you have rights to use. Exit codes of preflight separate resource, software and weight failures.

## Remaining blockers / done criteria

1. GPU host with working driver; preflight exit 0 (including CUDA kernel probes for xformers/FlashAttention).
2. Sources, engine venv, weights present; record revisions, sizes, SHA-256 (receipt) and move pins into the manifest.
3. First real video generated, decodable, with audio; report JSON stored (GPU, versions, settings, init/gen time, peak VRAM).
4. Human review of lip-sync, face stability, Arabic quality.
5. Licence review; build/test Docker image if used; durable queue, storage, TLS before production.
