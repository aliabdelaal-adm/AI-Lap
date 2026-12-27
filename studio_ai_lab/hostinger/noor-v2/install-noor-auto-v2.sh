#!/bin/bash
set -euo pipefail
umask 022
[[ $# -eq 1 && "$1" =~ ^[0-9a-f]{40}$ ]] || { echo "Usage: bash install-noor-auto-v2.sh COMMIT"; exit 2; }
[[ -d public_html && -f public_html/core.php ]] || { echo "Run in dubaii.studio domain folder"; exit 2; }
[[ ! -e public_html/noor-auto-v2.php && ! -e public_html/noor-auto-v2 ]] || { echo "Refusing to overwrite existing files"; exit 3; }
stage=$(mktemp -d .noor-auto-v2-stage.XXXXXX)
echo "Staging in $stage"
mkdir -p "$stage/assets/vendor/ort" "$stage/assets/vendor/ocr/core" "$stage/assets/vendor/ocr/lang" "$stage/assets/models/onnx" "$stage/assets/models/voice_styles" "$stage/pkg"
base="https://raw.githubusercontent.com/aliabdelaal-adm/AI-Lap/$1/studio_ai_lab/hostinger/noor-v2"
dl(){ curl -fsSL --retry 1 --connect-timeout 15 --max-time 300 "$1" -o "$2"; }
dl "$base/noor-auto-v2.php" "$stage/noor-auto-v2.php"
echo "087bc6d575b58f750530b3c47adf896d4de7f9ac3fbd6786b7115b7277d28d81  $stage/noor-auto-v2.php" | sha256sum -c -
dl "$base/app.js" "$stage/assets/app.js"
echo "f6aba273258d528593c6df32d89616cb3dec019253697f23ab3c3e7e70756aa6  $stage/assets/app.js" | sha256sum -c -
dl "$base/style.css" "$stage/assets/style.css"
echo "e0e6679fdf1b5533388390dd3be9d3520bb98c2b44863001674a95c34f2e0fd0  $stage/assets/style.css" | sha256sum -c -
dl "$base/voice-worker.js" "$stage/assets/voice-worker.js"
echo "c61ca42707a995a4abb54295f97d5be8d76dc824494df9e254698f89a830eb5d  $stage/assets/voice-worker.js" | sha256sum -c -
dl "$base/supertonic-helper.js" "$stage/assets/supertonic-helper.js"
echo "b5d9f3f4954f0409eee6f837eb1defa21ba93b8bfad4b47edaf75585c76a29d4  $stage/assets/supertonic-helper.js" | sha256sum -c -
dl "$base/supertonic-code-LICENSE.txt" "$stage/assets/supertonic-code-LICENSE.txt"
echo "0dfe0d0ba84416fe3879d9a34f4909d8d0137c78d1e95834177b0414ac096fa2  $stage/assets/supertonic-code-LICENSE.txt" | sha256sum -c -
dl "$base/music.mp3" "$stage/assets/music.mp3"
echo "354ee4595a33e3a5f0b73274a49f61a8289a0dd45ba2f530de32cce5aba9d46b  $stage/assets/music.mp3" | sha256sum -c -
echo "Downloading pinned local runtime files"
dl "https://registry.npmjs.org/onnxruntime-web/-/onnxruntime-web-1.22.0.tgz" "$stage/pkg/p0.tgz" &
p0=$!
dl "https://registry.npmjs.org/tesseract.js/-/tesseract.js-6.0.1.tgz" "$stage/pkg/p1.tgz" &
p1=$!
dl "https://registry.npmjs.org/tesseract.js-core/-/tesseract.js-core-6.0.0.tgz" "$stage/pkg/p2.tgz" &
p2=$!
dl "https://registry.npmjs.org/@tesseract.js-data/ara/-/ara-1.0.0.tgz" "$stage/pkg/p3.tgz" &
p3=$!
dl "https://registry.npmjs.org/@tesseract.js-data/eng/-/eng-1.0.0.tgz" "$stage/pkg/p4.tgz" &
p4=$!
wait "$p0" "$p1" "$p2" "$p3" "$p4"
echo "51dffe101a3a9a1b9a416b7f3a368e93488d5a35ea26879e305afac50104459748647d8e5a91b3bae8f3ee57ee3818d46ba4c413fb1ce276fb0dae5d34bdf87e  $stage/pkg/p0.tgz" | sha512sum -c -
mkdir "$stage/pkg/p0"
tar -xzf "$stage/pkg/p0.tgz" -C "$stage/pkg/p0" --strip-components=1
echo "fec3ef32fac2b60c673510a36d361bafb051bb4c9f583b0c650d9afd3e5a37f2f5b7cc1440dead4d6bfaa7a170ce9a04040d23acdd940f6497e1040545da036c  $stage/pkg/p1.tgz" | sha512sum -c -
mkdir "$stage/pkg/p1"
tar -xzf "$stage/pkg/p1.tgz" -C "$stage/pkg/p1" --strip-components=1
echo "d509dc9bff6828cef182b417657341f8d461d7daa25c687196b47c13015b2b949a51b3d99d2e4e32d3ff821b6a7dddb786caf566f65b6637ae00670cc5dfe8a0  $stage/pkg/p2.tgz" | sha512sum -c -
mkdir "$stage/pkg/p2"
tar -xzf "$stage/pkg/p2.tgz" -C "$stage/pkg/p2" --strip-components=1
echo "6c1eb402fe9db2ff4b454ae568ce928270308d4a5d6da9f0f497f799b8430990215fb0a9f2eed88c8f0459f0af3211f74764094ffd8403c7228ea3c034e87068  $stage/pkg/p3.tgz" | sha512sum -c -
mkdir "$stage/pkg/p3"
tar -xzf "$stage/pkg/p3.tgz" -C "$stage/pkg/p3" --strip-components=1
echo "99b4ee9a6e8a40f507cb34cf41a17739b5d89f1d12aaa7d5da769ba855500700fa2a5ecf84648b4b33a57c54d6cb43f7063821692280d96f46075f4993e65c4e  $stage/pkg/p4.tgz" | sha512sum -c -
mkdir "$stage/pkg/p4"
tar -xzf "$stage/pkg/p4.tgz" -C "$stage/pkg/p4" --strip-components=1
cp "$stage/pkg/p0/dist/ort.wasm.min.mjs" "$stage/assets/vendor/ort/ort.wasm.min.mjs"
echo "6ef726f355b791129f7ddf3f62e7877a16b9b777abe87004b8ab306e6b9cf265  $stage/assets/vendor/ort/ort.wasm.min.mjs" | sha256sum -c -
cp "$stage/pkg/p0/dist/ort-wasm-simd-threaded.mjs" "$stage/assets/vendor/ort/ort-wasm-simd-threaded.mjs"
echo "30dd851d9c00622940500f71ddd2ff8820c5cb65270816080175b958705385a8  $stage/assets/vendor/ort/ort-wasm-simd-threaded.mjs" | sha256sum -c -
cp "$stage/pkg/p0/dist/ort-wasm-simd-threaded.wasm" "$stage/assets/vendor/ort/ort-wasm-simd-threaded.wasm"
echo "71aef04959c5c1b6de461b6538e2058e306610034a85aad2742d0c7fd4533fe4  $stage/assets/vendor/ort/ort-wasm-simd-threaded.wasm" | sha256sum -c -
cp "$stage/pkg/p1/dist/tesseract.esm.min.js" "$stage/assets/vendor/ocr/tesseract.esm.min.js"
echo "da6267cfe5036ae718a59eece3b5744a4655b0b8faa9f16259362b783d74c9bb  $stage/assets/vendor/ocr/tesseract.esm.min.js" | sha256sum -c -
cp "$stage/pkg/p1/dist/worker.min.js" "$stage/assets/vendor/ocr/worker.min.js"
echo "38645599043239c0eb6db08a6504a92dcdc292200535f3e9339cd77c4443b842  $stage/assets/vendor/ocr/worker.min.js" | sha256sum -c -
cp "$stage/pkg/p1/dist/worker.min.js.LICENSE.txt" "$stage/assets/vendor/ocr/worker.min.js.LICENSE.txt"
echo "45f54171aeaa1d10c0c1a66f374b7bba1f02472b1487fbe892eec04f840002ac  $stage/assets/vendor/ocr/worker.min.js.LICENSE.txt" | sha256sum -c -
cp "$stage/pkg/p1/dist/tesseract.min.js.LICENSE.txt" "$stage/assets/vendor/ocr/tesseract.min.js.LICENSE.txt"
echo "cdf963ced7d25a0f98901a547647b4d6e2dbe0197fd78c87a059a87b0e542fe2  $stage/assets/vendor/ocr/tesseract.min.js.LICENSE.txt" | sha256sum -c -
cp "$stage/pkg/p2/tesseract-core-lstm.wasm.js" "$stage/assets/vendor/ocr/core/tesseract-core-lstm.wasm.js"
echo "775a35df6f2ae100e02609443e6bd5cafcd07983dd6175454ca4a432a7730687  $stage/assets/vendor/ocr/core/tesseract-core-lstm.wasm.js" | sha256sum -c -
cp "$stage/pkg/p2/tesseract-core-simd-lstm.wasm.js" "$stage/assets/vendor/ocr/core/tesseract-core-simd-lstm.wasm.js"
echo "9d7c43fb206dc9f48475228b46bf35f888fa9e6259da2e67d5a75c77049f2dc7  $stage/assets/vendor/ocr/core/tesseract-core-simd-lstm.wasm.js" | sha256sum -c -
cp "$stage/pkg/p2/LICENSE" "$stage/assets/vendor/ocr/core/LICENSE"
echo "c6596eb7be8581c18be736c846fb9173b69eccf6ef94c5135893ec56bd92ba08  $stage/assets/vendor/ocr/core/LICENSE" | sha256sum -c -
cp "$stage/pkg/p3/4.0.0_best_int/ara.traineddata.gz" "$stage/assets/vendor/ocr/lang/ara.traineddata.gz"
echo "f4746c44b02342dd5b3d4f0198000f47d7c49f1a229e63e0f436c0592dcd9639  $stage/assets/vendor/ocr/lang/ara.traineddata.gz" | sha256sum -c -
cp "$stage/pkg/p4/4.0.0_best_int/eng.traineddata.gz" "$stage/assets/vendor/ocr/lang/eng.traineddata.gz"
echo "45b4cb346724ac1774f1c36f42f182b887bcdb28ebe63e6fff90ac41f3fcff91  $stage/assets/vendor/ocr/lang/eng.traineddata.gz" | sha256sum -c -
echo "Downloading verified speech models; no inference API"
hf="https://huggingface.co/supertone-oss-archive/supertonic-3/resolve/aafc6e32416a594460b32413efc49d7fe4ce6d46"
dl "$hf/onnx/duration_predictor.onnx" "$stage/assets/models/onnx/duration_predictor.onnx" &
m0=$!
dl "$hf/onnx/text_encoder.onnx" "$stage/assets/models/onnx/text_encoder.onnx" &
m1=$!
dl "$hf/onnx/tts.json" "$stage/assets/models/onnx/tts.json" &
m2=$!
dl "$hf/onnx/unicode_indexer.json" "$stage/assets/models/onnx/unicode_indexer.json" &
m3=$!
dl "$hf/onnx/vector_estimator.onnx" "$stage/assets/models/onnx/vector_estimator.onnx" &
m4=$!
dl "$hf/onnx/vocoder.onnx" "$stage/assets/models/onnx/vocoder.onnx" &
m5=$!
dl "$hf/voice_styles/F2.json" "$stage/assets/models/voice_styles/F2.json" &
m6=$!
dl "$hf/LICENSE" "$stage/assets/models/LICENSE" &
m7=$!
wait "$m0" "$m1" "$m2" "$m3" "$m4" "$m5" "$m6" "$m7"
echo "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db  $stage/assets/models/onnx/duration_predictor.onnx" | sha256sum -c -
echo "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff  $stage/assets/models/onnx/text_encoder.onnx" | sha256sum -c -
echo "42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09  $stage/assets/models/onnx/tts.json" | sha256sum -c -
echo "9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f  $stage/assets/models/onnx/unicode_indexer.json" | sha256sum -c -
echo "883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c  $stage/assets/models/onnx/vector_estimator.onnx" | sha256sum -c -
echo "085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba  $stage/assets/models/onnx/vocoder.onnx" | sha256sum -c -
echo "7c722c6a72707b1a77f035d67f0d1351ba187738e06f7683e8c72b1df3477fc6  $stage/assets/models/voice_styles/F2.json" | sha256sum -c -
echo "0d944a9110fed9a9602d60e0423a272903e7bd21ab060490774efc77c2275e9f  $stage/assets/models/LICENSE" | sha256sum -c -
php -l "$stage/noor-auto-v2.php"
printf "%s\n" "Options -Indexes" "AddType application/javascript .js .mjs" "AddType application/wasm .wasm" "AddType application/octet-stream .onnx .gz" "<IfModule mod_headers.c>" "  Header set Cache-Control \"public, max-age=2592000\"" "</IfModule>" > "$stage/assets/.htaccess"
test ! -e public_html/noor-auto-v2 && test ! -e public_html/noor-auto-v2.php
mv "$stage/assets" public_html/noor-auto-v2
install -m 644 "$stage/noor-auto-v2.php" public_html/noor-auto-v2.php
echo "NOOR_AUTO_V2_DEPLOYED"
du -sh public_html/noor-auto-v2
php -l public_html/noor-auto-v2.php
