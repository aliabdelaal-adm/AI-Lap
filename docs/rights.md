# Rights and attribution matrix

This is an engineering inventory, not legal advice. Review the exact code, weight, dataset, and version terms before use.

| Component | Current finding | Commercial/redistribution decision |
|---|---|---|
| Dubai Studio AI Lab code and dependencies | Web-service requirements are pinned, but the upstream engine has broad, mostly unpinned requirements. | Choose and publish a project license; audit exact resolved transitive dependencies before release. |
| InfiniteTalk source archive/code | `InfiniteTalk-main.zip` contains source at the recorded commit; root `LICENSE.txt` is Apache-2.0. | Preserve notices and review patent/trademark terms; do not treat source license as the weights license. |
| InfiniteTalk weights | Upstream README says models in its repository are Apache-2.0. | Verify the exact Hub model card/revision and each file before redistribution or hosted inference. |
| Wan2.1 base weights | Separate, required Wan2.1-I2V-14B-480P checkpoint. | Exact model-card terms not verified; no commercial approval inferred. |
| Chinese Wav2Vec2 encoder | Required by `custom_init()` for both the Wav2Vec2 model and feature extractor. Upstream directs users to download the repo, then overwrite `model.safetensors` from `refs/pr/1`. | Model-card/license and the PR artifact's provenance not verified; preserve that upstream-required artifact and block commercial use pending review. |
| Vendored Kokoro code | `generate_infinitetalk.py` imports `KPipeline` unconditionally, but local-file audio mode does not call TTS or load its model/voice weights. No separate Kokoro license/provenance file is in the archive; the repository root Apache license exists. | Confirm vendored-code provenance and applicable license; review Kokoro model/voice licenses before enabling `audio_mode=tts`. |
| Active Python / media dependencies | PyTorch, Transformers, Diffusers, xformers, FlashAttention, librosa, numpy, einops, soundfile, pyloudnorm, imageio, Kokoro/misaki and FFmpeg are involved in or imported by the path. Exact dependency licenses/build options are not audited. | Pin and audit actual resolved packages, including FFmpeg build configuration, before commercial hosting. |
| HunyuanVideo and other candidates | Not integrated; several need a version-specific/custom-license review. | Not approved for use, hosting, or redistribution. |
| Customer media and outputs | Must be governed by customer consent, privacy, publicity, and applicable law. | No rights are granted by this repository; retain only as long as configured and authorized. |
| Third-party APIs | No connector is configured. | If added, disclose provider, pricing, data handling, and API restrictions independently. |

Serving a model as a service and redistributing its weights are distinct legal questions. Keep model attribution, license texts, notices, revisions, and artifacts in an auditable manifest. Never merge weights across unrelated architectures or describe model routing as training a new foundation model.
