# Dubai Studio AI Lab

مسار مستقل لإنتاج إعلانات MP4 بدون مفاتيح لخدمات الذكاء الاصطناعي المدفوعة. لا يشتري موارد ولا يرجع إلى Veo أو Gemini أو Shotstack تلقائيًا.

## المحركات

| المحرك | طريقة العمل | الحالة |
|---|---|---|
| `local-ad` | FFmpeg على CPU، يحرك الصور ويضيف الصوت ويحافظ على صورة المنتج، 720p، 25fps | اختُبر بملفات حقيقية محليًا؛ لا يحتاج GPU |
| `infinitetalk` | محرك مفتوح المصدر لفيديو ناطق من صورة وصوت باستخدام CUDA | كود الربط موجود؛ الأوزان وموارد GPU غير متوفرة في بيئة الاختبار؛ جودة العربية والترخيص الكامل لم يُعتمدا |

**فرق مهم:** المسار الأول مونتاج آلي بالصور الموجودة وليس توليد مشاهد جديدة أو تحريك شفاه. وصف المشهد فيه محفوظ فقط. المسار الثاني توليد عصبي حقيقي عند تثبيت الأوزان وتوفير GPU مناسب وتشغيل اختبار قبول. كلاهما لا يتطلب API مدفوعة، لكن البنية التحتية وحصص السحابة قد تكون مدفوعة؛ لا ننشئ موارد سحابية.

الخدمة ما زالت نموذجًا أوليًا داخليًا؛ لا تعرضها مباشرة للجمهور قبل إضافة طابور دائم وحصص إجمالية وتخزين آمن وعزل عمليات الوسائط واختبار التحميل.

## التشغيل محليًا أو على VPS قائم

يتطلب Python 3.10+ وFFmpeg **مع libx264 وAAC** وFFprobe. لا تُنزّل أوزان النماذج تلقائيًا. راجع [دليل التشغيل والربط](docs/free-video-deployment.md).

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
# رمز محلي مؤقت, لا يُنشر في Git أو في واجهة عامة.
export STUDIO_API_TOKENS="$(python -c 'import json,secrets; print(json.dumps({"local":secrets.token_urlsafe(32)}))')"
uvicorn studio_ai_lab.app:app --host 127.0.0.1 --port 8000
```

افتح `http://127.0.0.1:8000/` وأدخل الرمز الذي أُنشئ في بيئتك الآمنة. التوثيق في `/docs`. لا تعرض الخدمة للإنترنت دون TLS وتخزين أسرار مُدار وحدود وصول على مستوى الشبكة. البيانات في `./data` افتراضيًا ويمكن تغييرها عبر `STUDIO_DATA_DIR`.

## API

- `GET /health` — المحركات المهيأة؛ لا يعني ذلك نجاح استدلال GPU.
- `GET /v1/system/resources` — موارد CUDA.
- `GET /v1/models` — سجل النماذج ودرجة التحقق.
- `POST /v1/jobs` — multipart: `image`, `audio`, `scene`؛ `model=local-ad` لمسار CPU؛ `product_image` اختياري؛ `aspect=portrait|landscape|square`؛ `seed` اختياري لمحرك InfiniteTalk. للعملاء القدامى، غياب حقل model يبقي اختيار InfiniteTalk السابق ولا يتحول تلقائيًا لمحرك آخر.
- `GET /v1/jobs`, `GET /v1/jobs/{id}`, `POST /v1/jobs/{id}/cancel`, `GET /v1/jobs/{id}/output`.
- طلبات `/v1` تتطلب Bearer token مستقلًا لكل مستخدم. لا يوجد أي اشتراك خارجي مرتبط بهذا الرمز.
- الصورة الرئيسية وصورة المنتج: PNG/JPEG/WebP حتى 20 MiB للصورة و25 ميغابكسل. الصوت: WAV/MP3/M4A حتى 100 MiB و0.5–60 ثانية. لا يعاد التوليد تلقائيًا.

## الاختبارات

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

تتضمن اختبارات التكامل ملفات صور حقيقية وصوتًا صامتًا اصطناعيًا، وقراءة MP4 الناتج عبر FFprobe للتحقق من H.264/AAC، المقاس والمدة، وحماية التنزيل. لم تختبر جودة إعلان حقيقي لمنتج فاخر من الآخر ولم تُشغّل نماذج GPU.

راجع [البنية التقنية](docs/architecture.md)، و[سجل النماذج](docs/models.md)، و[مصفوفة الحقوق](docs/rights.md)، و[التشغيل والموارد](docs/operations.md).

### Noor Free Auto (offline single-image preview)

This CPU-only, opt-in prototype accepts one image. Tesseract (Arabic + English)
extracts words, a conservative template builds the ad, Chatterbox Multilingual
V3 GGUF generates speech using an authorized reference, local faster-whisper
transcribes it for comparison, and FFmpeg renders a 1080 × 1920 H.264/AAC
preview. It does not generate new visual scenes or perform lip sync. Neither
an ASR match nor a model license guarantees natural Emirati speech; listening
review is required before commercial publication. No inference API, cloud
fallback, automatic download, or automatic publishing is used.

Provision the approved reference privately, Python with faster-whisper,
Tesseract Arabic/English language data, FFmpeg, and the local chatterbox.cpp
CLI and compatible quantized model files. Set absolute local paths via:
`STUDIO_FREE_AUTO_PYTHON`, `STUDIO_FREE_AUTO_CLI`, `STUDIO_FREE_AUTO_T3`,
`STUDIO_FREE_AUTO_DECODER`, `STUDIO_FREE_AUTO_REFERENCE`,
`STUDIO_FREE_AUTO_TESSDATA`, `STUDIO_FREE_AUTO_ASR`; set
`STUDIO_FREE_AUTO_ENABLED=1` only once the assets and host resources have been
verified. Model assets and the private reference are not committed. Use
`model=free-auto` and only the image in POST /v1/jobs. The authenticated
quality endpoint reports the OCR, intended script and observed transcription.
Existing hosting, compute and storage costs are separate from API charges.
