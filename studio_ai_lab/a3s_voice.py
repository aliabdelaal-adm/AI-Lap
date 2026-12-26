"""Explicitly local Arabic-UAE custom-voice synthesizer (A3S, Apache-2.0)."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path

def synthesize(model_dir: Path, text: str, output: Path, seed: int = 42) -> None:
    # Runtime must be fully provisioned. Prevent remote model lookups/telemetry.
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    if not (model_dir / "model.safetensors").is_file() or not (model_dir / "speech_tokenizer" / "model.safetensors").is_file():
        raise RuntimeError("A3S local weights/tokenizer missing; no remote fallback.")
    expected = {
        "model.safetensors": "ea9879066b9642c792b9066d6bc3757c15ded26f0f29fa25a06d0a16de7475ba",
        "speech_tokenizer/model.safetensors": "836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258",
    }
    for name, digest in expected.items():
        with (model_dir / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise RuntimeError("Pinned A3S checkpoint hash mismatch")
    import torch
    import soundfile as sf
    from qwen_tts import Qwen3TTSModel
    torch.set_num_threads(min(6, os.cpu_count() or 2))
    torch.set_num_interop_threads(1)
    torch.manual_seed(seed)
    # No trust_remote_code, arbitrary repo identifiers, hosted inference or cloning.
    print("Loading local A3S", flush=True)
    model = Qwen3TTSModel.from_pretrained(
        str(model_dir.resolve()), device_map="cpu", dtype=torch.bfloat16,
        attn_implementation="sdpa", local_files_only=True,
    )
    if "arabic-uae" not in model.get_supported_languages() or "hanouf" not in model.get_supported_speakers():
        raise RuntimeError("Installed checkpoint lacks the required UAE voice configuration.")
    print("Synthesizing Arabic-UAE Hanouf", flush=True)
    with torch.inference_mode():
        waves, sample_rate = model.generate_custom_voice(
            text=text, language="arabic-uae", speaker="hanouf",
            temperature=0.65, top_p=0.9, repetition_penalty=1.08,
            subtalker_temperature=0.3, max_new_tokens=320,
            non_streaming_mode=True,
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output), waves[0], sample_rate, subtype="PCM_16")
    print(f"Output: {len(waves[0])/sample_rate:.2f}s at {sample_rate} Hz", flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--seed", type=int, default=42)
    a=p.parse_args()
    synthesize(a.model_dir,a.text,a.output,a.seed)

if __name__ == "__main__": main()
