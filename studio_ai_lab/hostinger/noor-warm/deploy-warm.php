<?php
// Scope the natural narration patch to the existing advanced editor only.
if(PHP_SAPI!=='cli')exit(2);
function fail($s){fwrite(STDERR,$s.PHP_EOL);exit(1);}
function exact($s,$a,$b){if(substr_count($s,$a)!==1)fail('Unexpected patch anchor: '.$a);return str_replace($a,$b,$s);}
$d=getcwd().'/public_html/free-editor/auto';$stage=__DIR__;
$module=$stage.'/noor-chat24-warm.mjs';
if(!is_file($module)||hash_file('sha256',$module)!=='1de6aaad8b05fb28e74ffee04e7e3f1df360d903903a7503a529f7c603ca12d3')fail('Warm module hash mismatch.');
$js=$d.'/emirati.js';$html=$d.'/emirati.html';$s=file_get_contents($js);$h=file_get_contents($html);
if(!is_string($s)||!is_string($h))fail('Wrong site path.');
if(strpos($s,'noor-chat24-warm.mjs')!==false)fail('This update is already deployed.');
$s=exact($s,"import {loadChat24Noor,warmChat24Noor,mixNoorMusic} from './noor-chat24-fast.mjs?v=1';","import {loadChat24Noor,warmChat24Noor,mixNoorMusic,bindNoorAudition} from './noor-chat24-warm.mjs?v=6';");
$s=exact($s,"if(product){scenes.push", "if(product&&name==='الحبول'){scenes.push(['هَلَّا وَالله، شُوفُوا وِيَّاي هَالحُبُول'+brandScript+'.',name+(brand?' · فاخر من الآخر':'')]);}else if(product){scenes.push");
$s=exact($s,'const gaps=[.36,.46,.32,.27]','const gaps=[.20,.30,.22,.24]');
$s=exact($s,'const lead=Math.round(rate*.24),tail=Math.round(rate*.48)','const lead=Math.round(rate*.15),tail=Math.round(rate*.35)');
$s.="\n// The optional audition uses the same speech engine as all generated videos.\nbindNoorAudition();\n";
$h=exact($h,'emirati.js?v=chat24-noor-fast-5','emirati.js?v=chat24-noor-warm-6');
$preview='<details style="margin:6px 0 14px;text-align:right"><summary style="cursor:pointer;color:#e7bc75;font-size:14px">معاينة نبرة نور الدافئة</summary><div style="padding:8px 0"><button class="demo" id="noor-audition" type="button">جرّب صوت نور — إعلان الحبول</button><p id="noor-audition-status" role="status" aria-live="polite" style="font-size:13px;margin:6px 0"></p><audio id="noor-audition-player" controls hidden style="width:100%;margin:4px 0"></audio><a id="noor-audition-download" hidden download="Noor-Habool-Voice-v6.wav">تنزيل معاينة الصوت</a></div></details>';
$h=exact($h,'<button class="primary" id="start"',$preview.'<button class="primary" id="start"');
$backup=$stage.'/backup';if(!mkdir($backup,0700))fail('Backup folder exists or failed.');
if(!copy($js,$backup.'/emirati.js')||!copy($html,$backup.'/emirati.html'))fail('Backup failed.');
if(file_exists($d.'/noor-chat24-warm.mjs'))fail('Warm module already exists; not overwriting.');
if(!copy($module,$d.'/noor-chat24-warm.mjs'))fail('Module copy failed.');
chmod($d.'/noor-chat24-warm.mjs',0644);
foreach([$js=>$s,$html=>$h] as $p=>$str){$tmp=$p.'.warm-new';if(file_put_contents($tmp,$str)===false||!rename($tmp,$p))fail('Cannot publish '.basename($p));chmod($p,0644);}
echo "NOOR_WARM_V6_DEPLOYED\n";foreach([$js,$html,$d.'/noor-chat24-warm.mjs'] as $p)echo basename($p).' '.hash_file('sha256',$p)."\n";
