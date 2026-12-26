<?php
declare(strict_types=1);
// Isolated additive module. Existing Studio authentication and CSRF protection.
require __DIR__.'/core.php';
security_headers();
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');
$root=dirname(__DIR__).'/.noor-cinematic-v1';
$conf=$root.'/config.php';
$cfg0=is_file($conf)?require $conf:[];
$workerHash=is_array($cfg0)?($cfg0['worker_hash']??''):'';
$action=(string)($_GET['action']??'');
function nc_json(array $v,int $status=200): never {http_response_code($status);header('Content-Type: application/json; charset=utf-8');echo json_encode($v,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);exit;}
function nc_error(string $msg,int $status=400): never {nc_json(['error'=>$msg],$status);}
function nc_read(string $path): array {
    if(!is_file($path))return [];
    $v=json_decode((string)file_get_contents($path),true);
    return is_array($v)?$v:[];
}
function nc_write(string $path,array $v):void {
    $tmp=$path.'.tmp-'.bin2hex(random_bytes(6));
    if(file_put_contents($tmp,json_encode($v,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR),LOCK_EX)===false)nc_error('تعذر حفظ المهمة.',500);
    chmod($tmp,0600);
    if(!rename($tmp,$path)){@unlink($tmp);nc_error('تعذر تحديث المهمة.',500);}
}
function nc_lock(string $root) {
    if(!is_dir($root)||!is_writable($root))nc_error('المحرك غير مهيأ على الخادم.',503);
    $fp=fopen($root.'/queue.lock','c');
    if(!$fp||!flock($fp,LOCK_EX))nc_error('المحرك مشغول، حاول لاحقاً.',503);
    return $fp;
}
function nc_job(string $root,string $id): string {
    if(!preg_match('/^[a-f0-9]{32}$/D',$id))nc_error('المهمة غير موجودة.',404);
    $path=$root.'/job-'.$id;
    if(!is_dir($path))nc_error('المهمة غير موجودة.',404);
    return $path;
}
function nc_online(string $root):bool {return ((int)(nc_read($root.'/heartbeat.json')['at']??0))>time()-75;}
function nc_owner(array $u):string {
    $id=$u['id']??$u['uid']??$u['user_id']??$u['email']??null;
    if(!is_scalar($id)||trim((string)$id)==='')nc_error('تعذر تحديد هوية المشترك.',403);
    return hash('sha256',(string)$id);
}
function nc_public(array $j): array {
    return ['id'=>$j['id'],'status'=>$j['status'],'error'=>$j['error']??null,
            'quality'=>$j['quality']??null,'script'=>$j['script']??null,
            'transcript'=>$j['transcript']??null,'publication_approved'=>false,
            'download'=>$j['status']==='ready'?'?action=download&id='.$j['id']:null];
}
function nc_send(string $file,string $type,string $filename):never {
    if(!is_file($file))nc_error('الملف غير موجود.',404);
    header('Content-Type: '.$type);header('Content-Disposition: attachment; filename="'.$filename.'"');
    header('Content-Length: '.filesize($file));readfile($file);exit;
}
function nc_gc(string $root):void {
    // Expire only the files created by this isolated preview queue.
    foreach(glob($root.'/job-*',GLOB_ONLYDIR)?:[] as $dir){
        $j=nc_read($dir.'/job.json');
        $age=time()-(int)($j['updated']??$j['created']??filemtime($dir));
        if($age>7200&&in_array($j['status']??'',['queued','running'],true)){
            $j['status']='failed';$j['error']='توقف جهاز الإنتاج قبل اكتمال المهمة.';$j['updated']=time();nc_write($dir.'/job.json',$j);
        } elseif($age>86400&&in_array($j['status']??'',['ready','failed'],true)){
            foreach(['source.jpg','source.png','source.webp','preview.mp4','job.json'] as $name)if(is_file($dir.'/'.$name))unlink($dir.'/'.$name);
            @rmdir($dir);
        }
    }
}
if(str_starts_with($action,'worker-')){
    $supplied=$_SERVER['HTTP_X_NOOR_WORKER']??'';
    if(!is_string($workerHash)||strlen($workerHash)!==64||!is_string($supplied)||!hash_equals($workerHash,hash('sha256',$supplied)))nc_error('Unauthorized worker',401);
    if(!is_dir($root))nc_error('Worker queue missing',503);
    if($action==='worker-input'){
        $dir=nc_job($root,(string)($_GET['id']??''));$j=nc_read($dir.'/job.json');
        if($j['status']!=='running')nc_error('Job not leased',409);
        $ext=$j['ext'];if(!in_array($ext,['jpg','png','webp'],true))nc_error('Invalid source',500);
        nc_send($dir.'/source.'.$ext,'application/octet-stream','source.'.$ext);
    }
    if($_SERVER['REQUEST_METHOD']!=='POST')nc_error('Method not allowed',405);
    $lock=nc_lock($root);
    if($action==='worker-heartbeat'){nc_write($root.'/heartbeat.json',['at'=>time()]);nc_json(['ok'=>true]);}
    if($action==='worker-claim'){
        nc_write($root.'/heartbeat.json',['at'=>time()]);nc_gc($root);
        $dirs=glob($root.'/job-*',GLOB_ONLYDIR)?:[];
        foreach($dirs as $dir){$j=nc_read($dir.'/job.json');if(($j['status']??'')==='running')nc_json(['job'=>null]);}
        foreach($dirs as $dir){$j=nc_read($dir.'/job.json');if(($j['status']??'')==='queued'){
            $j['status']='running';$j['updated']=time();nc_write($dir.'/job.json',$j);nc_json(['job'=>['id'=>$j['id'],'ext'=>$j['ext']]]);
        }}
        nc_json(['job'=>null]);
    }
    if(in_array($action,['worker-result','worker-fail'],true)){
        $id=(string)($_POST['id']??'');$dir=nc_job($root,$id);$j=nc_read($dir.'/job.json');
        if(($j['status']??'')!=='running')nc_error('Job not leased',409);
        $r=json_decode((string)($_POST['report']??'{}'),true);$r=is_array($r)?$r:[];
        $j['quality']=$r['speech_quality']??null;
        $j['script']=mb_substr((string)($r['plan']['script']??''),0,600);
        $j['transcript']=mb_substr((string)($r['speech_transcript']??''),0,600);
        $j['updated']=time();
        if($action==='worker-fail'||($j['quality']['automatic_gate_passed']??false)!==true){
            $j['status']='failed';$j['error']='لم يجتز الصوت فحص النطق المحلي؛ لم نستخدم بديلاً مدفوعاً.';
        }else{
            $f=$_FILES['video']??null;
            if(!$f||$f['error']!==UPLOAD_ERR_OK||$f['size']>40*1024*1024||!is_uploaded_file($f['tmp_name']))nc_error('Invalid video',422);
            $fp=fopen($f['tmp_name'],'rb');$sig=fread($fp,12);fclose($fp);
            if(substr($sig,4,4)!=='ftyp')nc_error('Invalid MP4',422);
            if(!move_uploaded_file($f['tmp_name'],$dir.'/preview.mp4'))nc_error('Upload failed',500);
            chmod($dir.'/preview.mp4',0600);
            $j['status']='ready';$j['error']=null;
        }
        nc_write($dir.'/job.json',$j);nc_json(['ok'=>true,'status'=>$j['status']]);
    }
    nc_error('Unknown worker action',404);
}
$user=identity($action===''); // existing Dubai Studio login, no separate accounts
session_open();$csrfToken=(string)($_SESSION['csrf']??'');
$owner=nc_owner($user);
if($action!==''){
    if($action==='status'){session_write_close();nc_json(['online'=>nc_online($root),'paid_api'=>false,'mode'=>'depth-aware-2.5D','voice'=>'Arabic-UAE / Hanouf','beta'=>true]);}
    if($action==='create'){
        if($_SERVER['REQUEST_METHOD']!=='POST')nc_error('Method not allowed',405);
        csrf();session_write_close();
        if(!nc_online($root))nc_error('جهاز الإنتاج غير متصل. لن يتم استخدام أي خدمة مدفوعة.',503);
        $lock=nc_lock($root);nc_gc($root);
        foreach(glob($root.'/job-*',GLOB_ONLYDIR)?:[] as $dir){
            $j=nc_read($dir.'/job.json');if(in_array($j['status']??'',['queued','running'],true))nc_error('يتم إنتاج فيديو آخر الآن. حاول لاحقاً.',429);
        }
        $f=$_FILES['image']??null;
        if(!$f||$f['error']!==UPLOAD_ERR_OK||$f['size']>12*1024*1024||!is_uploaded_file($f['tmp_name']))nc_error('اختر صورة أقل من 12 ميغابايت.');
        $info=@getimagesize($f['tmp_name']);$exts=['image/jpeg'=>'jpg','image/png'=>'png','image/webp'=>'webp'];
        if(!$info||!isset($exts[$info['mime']])||$info[0]*$info[1]>25000000)nc_error('صيغة أو أبعاد غير مدعومة.');
        $ext=$exts[$info['mime']];$id=bin2hex(random_bytes(16));$dir=$root.'/job-'.$id;
        if(!mkdir($dir,0700)||!move_uploaded_file($f['tmp_name'],$dir.'/source.'.$ext))nc_error('تعذر تخزين الصورة.',500);
        chmod($dir.'/source.'.$ext,0600);
        $j=['id'=>$id,'owner'=>$owner,'ext'=>$ext,'status'=>'queued','created'=>time(),'updated'=>time()];
        nc_write($dir.'/job.json',$j);nc_json(nc_public($j),202);
    }
    session_write_close();
    if(in_array($action,['job','download'],true)){
        $dir=nc_job($root,(string)($_GET['id']??''));$j=nc_read($dir.'/job.json');
        if(!hash_equals((string)($j['owner']??''),$owner))nc_error('المهمة غير موجودة.',404);
        if($action==='download'){
            if($j['status']!=='ready')nc_error('المعاينة لم تكتمل.',409);
            nc_send($dir.'/preview.mp4','video/mp4','noor-cinematic-preview.mp4');
        }
        nc_json(nc_public($j));
    }
    nc_error('المسار غير موجود.',404);
}
session_write_close();
?>
<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="csrf-token" content="<?=htmlspecialchars($csrfToken,ENT_QUOTES,'UTF-8')?>"><title>نور | الإنتاج السينمائي التجريبي</title>
<style>
:root{color-scheme:dark;--surface:#171f30;--gold:#efb75d;--ink:#f4f7ff;--muted:#a8b6cd}*{box-sizing:border-box}body{margin:0;background:#0b101b;font-family:system-ui,-apple-system,sans-serif;color:var(--ink);min-height:100vh}header{display:flex;justify-content:space-between;align-items:center;padding:18px 5vw;border-bottom:1px solid #28354b}a{color:var(--gold);text-decoration:none}.brand{font-weight:800}.shell{max-width:1160px;margin:0 auto;padding:42px 20px}.eyebrow{color:var(--gold);font-size:13px}.hero h1{font-size:clamp(30px,5vw,50px);margin:8px 0}.hero p{color:var(--muted);line-height:1.8;max-width:700px}.grid{display:grid;grid-template-columns:1.08fr .92fr;gap:20px;margin-top:28px}.panel{background:var(--surface);border:1px solid #2d3b51;border-radius:18px;padding:22px}.panel h2{font-size:19px;margin:0 0 15px}.drop{display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:235px;border:1.5px dashed #61718b;border-radius:14px;text-align:center;padding:17px;cursor:pointer;gap:12px}.drop:hover{border-color:var(--gold)}input{position:absolute;opacity:0;width:1px;height:1px}.drop img{max-width:100%;max-height:220px;object-fit:contain}.status{margin-top:12px;color:var(--muted);line-height:1.6}.primary{width:100%;padding:16px;border:none;border-radius:12px;background:var(--gold);color:#18120b;font-size:17px;font-weight:800;margin-top:18px;cursor:pointer}.primary:disabled{opacity:.45;cursor:not-allowed}.preview{aspect-ratio:9/16;max-height:520px;max-width:310px;margin:auto;background:#0b101b;border-radius:16px;display:flex;align-items:center;justify-content:center;text-align:center;color:var(--muted);overflow:hidden;padding:12px}.preview video{max-width:100%;max-height:100%;object-fit:contain}small{color:var(--muted)}.meta{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}.chip{border:1px solid #364963;color:#bfcee0;border-radius:100px;padding:7px 10px;font-size:12px}.chip.online{border-color:#3e8567;color:#83d7a9}.report{white-space:pre-line;font-size:14px;color:var(--muted);line-height:1.7}.dl{display:block;text-align:center;border:1px solid var(--gold);padding:13px;border-radius:10px;margin-top:14px}.notice{padding:14px;border:1px solid #454057;background:#242436;border-radius:10px;color:#f0d9aa;margin:18px 0}[hidden]{display:none!important}@media(max-width:760px){.grid{grid-template-columns:1fr}.shell{padding:25px 14px}}
</style></head><body>
<header><a href="/studio-app.php" class="brand">دبي استوديو</a><a href="/studio-app.php">العودة إلى الاستوديو</a></header>
<main class="shell"><div class="hero"><div class="eyebrow">نور · المعاينة التجريبية المحلية</div><h1>من صورة واحدة إلى إعلان متحرك.</h1><p>نص إعلاني من الصورة، تعليق إماراتي مولّد محليًا، ومونتاج متعدد اللقطات اعتمادًا على العمق. بدون استدعاء API مدفوع.</p><div class="meta"><span class="chip" id="connection">جارٍ فحص جهاز المعالجة</span><span class="chip">1080×1920 · MP4</span><span class="chip">تكلفة API: 0</span></div></div>
<div class="notice" id="notice">هذه نسخة تجريبية؛ لا يتم توليد مشاهد ثلاثية الأبعاد جديدة. تُرفض النتائج التي لا تجتاز فحص النطق، ويلزم الاستماع قبل النشر التجاري.</div>
<div class="grid"><section class="panel"><h2>صورة الإعلان</h2><label class="drop"><input type="file" id="image" accept="image/jpeg,image/png,image/webp"><img id="thumb" alt="صورة الإعلان" hidden><strong id="uploadText">اختر صورة واحدة</strong><small>JPG أو PNG أو WebP حتى 12 MB</small></label><button class="primary" id="make" disabled>ابدئي الإنتاج يا نور</button><p class="status" id="status" role="status" aria-live="polite">تُرسل الصورة عبر حسابك الخاص إلى جهاز المعالجة المتصل فقط.</p><p class="report" id="report"></p></section>
<section class="panel"><h2>المعاينة</h2><div class="preview"><span id="empty">يظهر الفيديو هنا بعد اكتمال الإنتاج وفحص النطق.</span><video id="video" controls playsinline hidden></video></div><a class="dl" id="download" hidden>تنزيل الفيديو</a></section></div></main>
<script src="/noor-cinematic.js" defer></script></body></html>
