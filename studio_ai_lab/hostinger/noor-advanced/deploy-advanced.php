<?php
// Scoped, non-destructive, reversible patch to the existing advanced editor.
if (PHP_SAPI!=='cli') exit(2);
function fail($s){fwrite(STDERR,$s.PHP_EOL);exit(1);}
function exactly($s,$from,$to){if(substr_count($s,$from)!==1)fail("Patch anchor absent or ambiguous: ".$from);return str_replace($from,$to,$s);}
$root=getcwd().'/public_html';$d=$root.'/free-editor/auto';$stage=__DIR__;
if(!is_file($d.'/emirati.js')||!is_file($d.'/emirati.html'))fail('Wrong website directory.');
$spec=['vendor/model.onnx'=>'08c1df048f2decbff3f86dc8e625e10ff3c8d5f66dfc97881c6974272f41ca5e','vendor/af_msa.bin'=>'129d447a7c9bdce1d5b6cb5ecb789bbfd9f427b7775131a97dfa5638583b3b92','noor-chat24-fast.mjs'=>'5224e3c8e16af296b8b648e813cde82a225916207db403ede7e3e08e36ad35ff'];
foreach($spec as $p=>$sum){$f=($p==='noor-chat24-fast.mjs'?$stage:$d).'/'.$p;if(!is_file($f)||hash_file('sha256',$f)!==$sum)fail('Asset mismatch: '.$p);}
$s=file_get_contents($d.'/emirati.js');$h=file_get_contents($d.'/emirati.html');
if(strpos($s,'noor-chat24-fast.mjs')!==false)fail('Already patched; no duplicate changes.');
$a=strpos($s,'async function loadEmirati(){');$b=strpos($s,'async function narration(plan){');
if($a===false||$b===false||$b<=$a||strpos(substr($s,$a,$b-$a),'voice.onnx')===false)fail('Original voice loader did not match.');
$s=substr($s,0,$a)."async function loadEmirati(){return await loadChat24Noor(status);}\n".substr($s,$b);
$s="import {loadChat24Noor,warmChat24Noor,mixNoorMusic} from './noor-chat24-fast.mjs?v=1';\n".$s;
$s=exactly($s,'const narr=await narration(plan);','const narr=await narration(plan);const mixedNarr=await mixNoorMusic(narr,status);');
$s=exactly($s,'renderFixed(image,analysis,narr)','renderFixed(image,analysis,mixedNarr)');
$s=exactly($s,'render(image,analysis,narr,ac)','render(image,analysis,mixedNarr,ac)');
$s.="\n// Begin loading voice assets during image selection; actual generation starts with the existing button.\n$('photo').addEventListener('change',warmChat24Noor);$('demo').addEventListener('click',warmChat24Noor);\n";
$h=exactly($h,'emirati.js?v=ocr-emirati-4','emirati.js?v=chat24-noor-fast-5');
if(strpos($h,'emirati.js?v=chat24-noor-fast-5')===false)fail('Cache version failed.');
$targets=[$d.'/emirati.js'=>$s,$d.'/emirati.html'=>$h];
foreach(['studio-app.php','noor-cinematic.php'] as $f){$path=$root.'/'.$f;if(!is_file($path))continue;$src=file_get_contents($path);
 if(strpos($src,'/free-editor/auto/emirati.html')!==false)continue;
 $old='<a href="/noor-auto-v2.php">نور — إنتاج فيديو تلقائي</a>';
 if(substr_count($src,$old)===1)$targets[$path]=str_replace($old,$old.'<a href="/free-editor/auto/emirati.html?v=5">نور — المحرك المتطور</a>',$src);
}
$backup=$stage.'/backup';if(!mkdir($backup,0700))fail('Backup folder exists or failed.');
foreach($targets as $path=>$data){if(!copy($path,$backup.'/'.basename($path)))fail('Backup failed.');if(file_put_contents($stage.'/'.basename($path).'.candidate',$data)===false)fail('Stage failed.');}
foreach($targets as $path=>$data){if(str_ends_with($path,'.php')){exec('php -l '.escapeshellarg($stage.'/'.basename($path).'.candidate'),$o,$code);if($code)fail('PHP syntax failed: '.$path);}}
$module=$d.'/noor-chat24-fast.mjs';
if(file_exists($module))fail('Module already exists; no overwrite.');
if(!copy($stage.'/noor-chat24-fast.mjs',$module))fail('Module deploy failed.');
chmod($module,0644);
// Confine updated MIME headers to a dedicated editor folder.
$ht=$d.'/.htaccess';$orig=is_file($ht)?file_get_contents($ht):"";
if(is_file($ht)&&!copy($ht,$backup.'/.htaccess'))fail('Cannot back up MIME settings.');
if(file_put_contents($ht,$orig."\n# Noor advanced local browser runtime\nAddType application/javascript .mjs .js\nAddType application/wasm .wasm\nAddType application/octet-stream .onnx .bin\n")===false)fail('MIME configuration failed.');
foreach($targets as $path=>$data){$temp=$path.'.noor-patch-tmp';if(file_put_contents($temp,$data)===false||!rename($temp,$path))fail('File publish failed: '.$path);chmod($path,0644);}
echo "NOOR_ADVANCED_PATCH_DEPLOYED\n";foreach(array_keys($targets) as $path)echo basename($path).' '.hash_file('sha256',$path)."\n";
