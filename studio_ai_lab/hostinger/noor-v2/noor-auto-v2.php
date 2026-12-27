<?php
declare(strict_types=1);
require __DIR__.'/core.php';
security_headers();
identity(true);
session_open();
session_write_close();
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');
header("Content-Security-Policy: default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; style-src 'self'; font-src 'self'; object-src 'none'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'");
?>
<!doctype html>
<html lang="ar" dir="rtl">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>نور | دبي استوديو — إنتاج تلقائي</title><link rel="stylesheet" href="noor-auto-v2/style.css?v=2"></head>
<body><header><a class="brand" href="/studio-app.php"><span class="mark">✦</span> دبي استوديو</a><a href="/studio-app.php" class="back">العودة للاستوديو</a></header>
<main><section class="intro"><div><p class="eyebrow">نور · الإنتاج المحلي</p><h1>صوّرها مرة.<br><em>حوّلها إلى إعلان.</em></h1><p>من صورة واحدة أو مجموعة صور إلى فيديو عمودي مع تعليق نسائي عربي بلهجة إعلانية إماراتية وموسيقى أصلية ومونتاج آلي.</p></div><div class="pill"><span></span> دون API مدفوع</div></section>
<div class="workspace"><section class="panel inputs"><h2>الصور</h2><p class="sub">اختر من 1 إلى 8 صور؛ يبدأ الإنتاج تلقائياً.</p><label class="drop" for="images"><span class="upload-icon">＋</span><strong>اختر الصور</strong><small>JPG · PNG · WebP، حتى 12 MB للصورة</small><input id="images" type="file" multiple accept="image/jpeg,image/png,image/webp"></label><div id="thumbs" class="thumbs"></div><p class="note">تُعالج صورك داخل جهازك ولا تُرفع إلى الخادم. في أول تشغيل تُحمّل ملفات نموذج الصوت المحلي (حوالي 400 MB) مرة واحدة، ثم يستخدم المتصفح النسخة المخزنة.</p><div class="progress" aria-live="polite"><div class="status-row"><span id="status">جاهزة لاختيار الصور</span><span id="percent">0%</span></div><progress id="progress" max="100" value="0"></progress><ol id="steps"><li>تحليل النصوص والمحتوى</li><li>بناء السيناريو تلقائيًا</li><li>توليد التعليق والنطق</li><li>تنقية الصوت ومزج الموسيقى</li><li>المونتاج وتصدير الفيديو</li></ol><p id="error" role="alert"></p></div><button id="retry" class="primary" hidden>إنتاج الفيديو مرة أخرى</button><button id="cancel" class="secondary" hidden>إلغاء الإنتاج</button></section>
<section class="panel preview"><div class="preview-head"><h2>الفيديو النهائي</h2><span id="meta">1080×1920</span></div><div class="stage" id="stage"><div id="placeholder"><span>✦</span><p>سيظهر الإعلان هنا</p></div><canvas id="canvas" width="1080" height="1920" hidden></canvas><video id="video" playsinline controls hidden></video></div><div class="output" id="output" hidden><a class="primary" id="download" download>تنزيل الفيديو</a><p id="script" class="script"></p></div><p class="note">نموذج Supertonic 3 المحلي يدعم العربية بصوت نسائي. اللهجة مستهدفة بالنص والتشكيل، وليست استنساخًا معتمدًا لصوت نور. يرجى الاستماع قبل النشر التجاري. التوليد البصري مونتاج من الصور الأصلية وليس خلق مشاهد جديدة.</p><details><summary>المحرك والترخيص</summary><p>Supertonic 3 (Open RAIL-M)، وTesseract.js (Apache-2.0). <a href="noor-auto-v2/models/LICENSE" target="_blank" rel="noopener">ترخيص نموذج الصوت</a>. استخدام مسؤول فقط؛ لا تنتحل هوية الآخرين ولا تستخدم محتوى دون إذن.</p></details></section></div></main>
<script type="module" src="noor-auto-v2/app.js?v=2"></script></body></html>
