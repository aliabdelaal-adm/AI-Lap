# Noor Auto Studio — browser-only automatic ad pipeline

This page is deployed separately from the existing site. It takes one image and one start action. Visual classification uses MobileNet v2; when the classifier cannot confidently identify a category, it selects neutral advertising wording. Four fully-vowelled Arabic script templates are spoken at runtime by Nabra; the original photo is composed and animated with synchronized camera movement. Speech is not a cloned voice. This is photo montage, not a generative image-to-video model.

## Nabra model assets

Nabra is currently **not published under its announced npm package name**. A request to both the npm registry and CDN returned 404, so use the audited upstream source commit rather than a nonexistent CDN package.

* https://github.com/Oddadmix/nabra-tts/tree/16b5281ce61993df3526740990cf845a3f3036f4
* https://huggingface.co/oddadmix/Nabra-7M-Distill-ONNX/tree/bbac0f1e6b001bfae89871be366a4b000180deb2

In an isolated build directory, use Node 22+ and the project's package lock:

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run build
./node_modules/.bin/esbuild dist/index.js --bundle --format=esm \
  --platform=browser --target=es2022 --minify \
  --external:node:* --external:fs --external:path --external:module \
  --external:url --external:worker_threads --external:crypto \
  --outfile=nabra.browser.mjs
```

Serve the following under `vendor/` relative to the page:

- `nabra.browser.mjs`
- model's `onnx/model.onnx` as `model.onnx`
- model's `voices/af_msa.bin` as `af_msa.bin`
- `ort/ort-wasm-simd-threaded.mjs`, `ort/ort-wasm-simd-threaded.wasm`, plus the corresponding `.jsep` variants from the locked onnxruntime-web distribution
- upstream `LICENSE`, `THIRD_PARTY_NOTICES.md`, official pinned source archive as `nabra-source.tar.gz`, and applicable dependency license/source notices.

Serve .mjs as JavaScript and .wasm as application/wasm. The model is loaded with absolute same-origin URLs and the WASM backend, one thread. No API key, paid inference, or GPU subscription is required. The first download is large. Keep the tab active during media recording.

The recorder tests codec support and prefers H.264/AAC; browsers that only support VP9/Opus may produce MP4 or WebM with those codecs, so verify downstream compatibility. The voice is also exported as 24 kHz PCM WAV.

Test with the built-in explicitly labelled demonstration image; it is not a real product. Verify at least one complete result by probing actual video and audio streams, duration, audio signal and frame rate.

## Fixed-frame export

Install the MIT-licensed browser wrapper `@ffmpeg/ffmpeg@0.12.15` and copy its `dist/esm/*.js` to `vendor/ffmpeg/`; preserve its license notices. The single-thread core `@ffmpeg/core@0.12.10` is downloaded directly from its public npm CDN package as static assets (not an inference service). The engine renders every 720x1280 frame independently and encodes 25fps H.264/AAC, with the original 24kHz WAV as audio. When the WASM encoder cannot load or fails, the interface displays the limitation and attempts the native recorder.
