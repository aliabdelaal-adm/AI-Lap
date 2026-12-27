import Tesseract from './vendor/ocr/tesseract.esm.min.js';
const $=id=>document.getElementById(id), canvas=$('canvas'), ctx=canvas.getContext('2d',{alpha:false});
const W=1080,H=1920,FPS=30, steps=[...$('steps').querySelectorAll('li')];
const local=p=>new URL(p,import.meta.url).href;
const backdrops=new WeakMap();
let generation=0,worker=null,ocr=null,audioContext=null,recorder=null,stream=null,selected=[],renderUrl='',thumbUrls=[];
const check=(id)=>{if(id!==generation)throw Error('CANCELLED');};
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v)),ease=x=>{const t=clamp(x,0,1);return t*t*(3-2*t);};
function status(text,pct,step){
 $('status').textContent=text;$('percent').textContent=Math.round(pct)+'%';$('progress').value=pct;
 steps.forEach((li,i)=>{li.classList.toggle('done',i<step);li.classList.toggle('active',i===step);});
}
function error(e){$('error').textContent='تعذر إكمال الإنتاج: '+String(e?.message||e).slice(0,220)+' — لم يتم استدعاء أي خدمة مدفوعة.';}
function release(){if(ocr){ocr.terminate().catch(()=>{});ocr=null;}if(worker){worker.terminate();worker=null;}if(recorder&&recorder.state!=='inactive')recorder.stop();if(stream)stream.getTracks().forEach(t=>t.stop());stream=null;recorder=null;if(audioContext){audioContext.close().catch(()=>{});audioContext=null;}}
function cancel(){generation++;release();$('images').disabled=false;$('cancel').hidden=true;$('retry').hidden=!selected.length;status('تم إيقاف الإنتاج',0,-1);}
$('cancel').addEventListener('click',cancel);
function norm(s){return s.normalize('NFKC').replace(/[\u064b-\u065f\u0670ـ]/g,'').replace(/[أإآ]/g,'ا').replace(/ى/g,'ي').replace(/\s+/g,' ').trim();}
const productList=[
 ['مالح','مَالِح','المَالِح'],['سحناه','سَحْناه','السحناه'],['سحناة','سَحْناه','السحناه'],['حبول','حْبُول','الحبول'],['نغر','نَغَر','النغر'],['كنعد','كَنْعَد','الكنعد'],['هامور','هامُور','الهامور'],['سلمون','سَلْمُون','السلمون'],['مانجو','مَانْجُو','المانجو'],['عسل','عَسَل','العسل'],['زيت الزيتون','زَيْت الزَّيْتُون','زيت الزيتون'],['نعيمي','نْعَيْمِي','النعيمي'],['ذبائح','ذَبَايِح','الذبائح'],['مجفف','مْجَفَّف','المجفف'],['بوكس','بُوكْس','البوكس']
];
export function planFromOCR(results){
 const all=norm(results.map(r=>r.text||'').join(' '));
 const reliable=norm(results.filter(r=>r.confidence>=42).map(r=>r.text).join(' '));
 const brand=/فاخر\s+من\s+الاخر|maleh\s*\.\s*vip/i.test(reliable);
 const hit=productList.find(([word])=>new RegExp('(^|[^\\p{L}])(?:ال)?'+word+'(?=$|[^\\p{L}])','u').test(reliable));
 const product=hit?.[2]||'', spoken=hit?.[1]||'';
 // Do not speak ambiguous numbers/discounts, never invent stock, composition or quality claims.
 const hook='هَلَا وَالله! شُوفُوا وَيَّاي.';
 let chunks,headline,caption,cta;
 if(brand&&product==='المالح'){
   chunks=[hook,'مَالِح فَاخِر مِن الآخِر.',/تراثنا|لمة|لمه/.test(all)?'طَعْم مِن تُرَاثْنَا. اخْتَارُوا اللِّي يِنَاسِبْكُمْ.':'شُوفُوا التَّفَاصِيل، وَاخْتَارُوا اللِّي يِنَاسِبْكُمْ.'];
   headline='مالح فاخر من الآخر';caption=/تراثنا/.test(all)?'طعم من تراثنا':'اللمة لها مالحها';cta='maleh.vip';
 }else if(brand&&spoken){
   chunks=[hook,'هَذَا '+spoken+'، مِن فَاخِر مِن الآخِر.','تَفَضَّلُوا شُوفُوا التَّفَاصِيل وَاخْتَارُوا اللِّي يِنَاسِبْكُمْ.'];headline=product+' من فاخر من الآخر';caption='اختاروا اللي يناسبكم';cta='maleh.vip';
 }else if(brand){
   chunks=[hook,'شُوفُوا هَالْعَرْض مِن فَاخِر مِن الآخِر.','اخْتَارُوا اللِّي يِنَاسِبْكُمْ.'];headline='فاخر من الآخر';caption='اكتشفوا التفاصيل';cta='maleh.vip';
 }else if(spoken){
   chunks=[hook,'شُوفُوا هَذَا '+spoken+'.','خُذُوا لَفَّة عَلَى التَّفَاصِيل، وَاخْتَارُوا اللِّي يِنَاسِبْكُمْ.'];headline=product;caption='اكتشفوا التفاصيل';cta='شوفوا التفاصيل';
 }else{
   chunks=[hook,'شُوفُوا هَالتَّفَاصِيل وَاخْتَارُوا اللِّي يِنَاسِبْكُمْ.'];headline='شوفوا ويّاي';caption='اكتشفوا التفاصيل';cta='شوفوا التفاصيل';
 }
 return{chunks,headline,caption,cta,brand,product,detected:!!(brand||product),rich:results.map(r=>norm(r.text||'').length>=24)};
}
async function readImages(bitmaps,id){
 try{
  ocr=await Tesseract.createWorker('ara+eng',1,{workerPath:local('./vendor/ocr/worker.min.js'),corePath:local('./vendor/ocr/core/'),langPath:local('./vendor/ocr/lang/'),workerBlobURL:false,gzip:true,logger:m=>{if(id===generation&&m.status==='recognizing text')status('قراءة الصورة '+(Math.round(m.progress*100))+'%',10+12*m.progress,0);}});
  await ocr.setParameters({tessedit_pageseg_mode:'11',preserve_interword_spaces:'1'});
  const out=[];
  for(let i=0;i<bitmaps.length;i++){
   check(id);status('تحليل الصورة '+(i+1)+'/'+bitmaps.length,9+Math.round(20*i/bitmaps.length),0);
   const im=bitmaps[i],s=Math.min(1,1600/Math.max(im.width,im.height));const c=document.createElement('canvas');c.width=Math.max(2,Math.round(im.width*s));c.height=Math.max(2,Math.round(im.height*s));c.getContext('2d').drawImage(im,0,0,c.width,c.height);
   const r=await ocr.recognize(c);out.push({text:String(r.data.text||'').slice(0,4000),confidence:r.data.confidence||0});
  }
  return out;
 }finally{if(ocr){await ocr.terminate().catch(()=>{});ocr=null;}}
}
function synthesize(chunks,id){
 return new Promise((resolve,reject)=>{
  worker=new Worker(local('./voice-worker.js'),{type:'module'});
  const timeout=setTimeout(()=>{if(worker)worker.terminate();reject(Error('انتهت مهلة نموذج الصوت المحلي. جرّب جهازًا بذاكرة أكبر.'));},420000);
  worker.onmessage=({data})=>{if(id!==generation){clearTimeout(timeout);reject(Error('CANCELLED'));return;}if(data.type==='status')status(data.message,data.percent,2);else if(data.type==='result'){clearTimeout(timeout);worker.terminate();worker=null;resolve(data);}else if(data.type==='error'){clearTimeout(timeout);worker.terminate();worker=null;reject(Error(data.message));}};
  worker.onerror=e=>{clearTimeout(timeout);if(worker){worker.terminate();worker=null;}reject(Error('خطأ في تشغيل نموذج الصوت المحلي: '+e.message));};
  worker.postMessage({action:'synthesize',chunks});
 });
}
// Suppress quiet breath/noise between words without removing voiced syllables.
export function cleanAudio(pcm,rate){
 const frame=Math.max(1,Math.round(rate*.018)),env=[];let sum=0,peak=0;
 for(let i=0;i<pcm.length;i+=frame){let s=0;for(let j=i;j<Math.min(i+frame,pcm.length);j++){const v=pcm[j];s+=v*v;peak=Math.max(peak,Math.abs(v));}env.push(Math.sqrt(s/Math.min(frame,pcm.length-i)));sum+=s;}
 if(peak<.002)throw Error('الصوت فارغ');
 const rms=Math.sqrt(sum/pcm.length),threshold=Math.max(.002,rms*.10);
 let first=env.findIndex(x=>x>threshold),last=env.length-1;while(last>first&&env[last]<threshold)last--;
 if(first<0)throw Error('تعذر استخلاص كلام واضح');
 const begin=Math.max(0,(first-2)*frame),end=Math.min(pcm.length,(last+3)*frame);
 const out=pcm.slice(begin,end);const gain=Math.min(2.8,.84/peak,.12/Math.max(.025,rms));
 let gate=1;
 for(let i=0;i<out.length;i++){const k=Math.floor((i+begin)/frame);const quiet=env[k]<threshold&&(env[k-1]??0)<threshold&&(env[k+1]??0)<threshold;const target=quiet?.07:1;gate+=(target-gate)*(quiet?.006:.05);out[i]=clamp(out[i]*gate*gain,-.91,.91);}
 const fade=Math.min(Math.floor(out.length/3),Math.round(rate*.018));for(let i=0;i<fade;i++){out[i]*=i/fade;out[out.length-1-i]*=i/fade;}return out;
}
function joinVoice(parts,rate){
 const cleaned=parts.map(p=>cleanAudio(p,rate)),gap=Math.round(rate*.23),lead=Math.round(rate*.30);
 const out=new Float32Array(lead+cleaned.reduce((a,p)=>a+p.length,0)+gap*(cleaned.length-1));
 let p=lead;for(let i=0;i<cleaned.length;i++){out.set(cleaned[i],p);p+=cleaned[i].length+gap;}return out;
}
async function mixAudio(speech,rate,duration){
 const ac=new OfflineAudioContext(2,Math.ceil(duration*48000),48000);
 const vb=ac.createBuffer(1,speech.length,rate);vb.copyToChannel(speech,0);const v=ac.createBufferSource();v.buffer=vb;
 const hp=ac.createBiquadFilter();hp.type='highpass';hp.frequency.value=70;
 const warm=ac.createBiquadFilter();warm.type='peaking';warm.frequency.value=230;warm.Q.value=.8;warm.gain.value=1.2;
 const air=ac.createBiquadFilter();air.type='highshelf';air.frequency.value=6500;air.gain.value=-1.8;
 const compressor=ac.createDynamicsCompressor();compressor.threshold.value=-18;compressor.knee.value=20;compressor.ratio.value=2.8;compressor.attack.value=.008;compressor.release.value=.16;
 const master=ac.createGain();master.gain.value=.95;master.connect(ac.destination);v.connect(hp).connect(warm).connect(air).connect(compressor).connect(master);v.start(0);
 const res=await fetch(local('./music.mp3'),{cache:'force-cache'});if(!res.ok)throw Error('ملف الخلفية الموسيقية غير متاح.');
 const mb=await ac.decodeAudioData(await res.arrayBuffer()),m=ac.createBufferSource();m.buffer=mb;m.loop=duration>mb.duration;const mg=ac.createGain();mg.gain.setValueAtTime(0,0);mg.gain.linearRampToValueAtTime(.16,.28);mg.gain.linearRampToValueAtTime(.085,.65);const voiceEnd=speech.length/rate;mg.gain.setValueAtTime(.085,Math.min(voiceEnd,duration-.8));mg.gain.linearRampToValueAtTime(.19,Math.min(duration-.5,voiceEnd+.65));mg.gain.setValueAtTime(.19,Math.max(Math.min(duration-.5,voiceEnd+.65),duration-.45));mg.gain.linearRampToValueAtTime(0,duration);m.connect(mg).connect(master);m.start(0);m.stop(duration);
 return await ac.startRendering();
}
function cover(im,x,y,w,h,scale=1){const k=Math.max(w/im.width,h/im.height)*scale;const iw=im.width*k,ih=im.height*k;ctx.drawImage(im,x+(w-iw)/2,y+(h-ih)/2,iw,ih);}
function contain(im,x,y,w,h,zoom=1){const k=Math.min(w/im.width,h/im.height)*zoom,iw=im.width*k,ih=im.height*k;ctx.drawImage(im,x+(w-iw)/2,y+(h-ih)/2,iw,ih);}
function text(s,x,y,size,color,align='center',max=960){ctx.save();ctx.direction='rtl';ctx.textAlign=align;ctx.textBaseline='middle';ctx.font='bold '+size+'px Tahoma, Arial, sans-serif';ctx.fillStyle=color;ctx.fillText(s,x,y,max);ctx.restore();}
function frameFor(im,caption,progress,rich,detail=false){
 ctx.fillStyle='#0b1220';ctx.fillRect(0,0,W,H);
 let b=backdrops.get(im);if(!b){b=document.createElement('canvas');b.width=270;b.height=480;const bc=b.getContext('2d'),k=Math.max(310/im.width,520/im.height);bc.filter='blur(10px) brightness(0.50)';bc.drawImage(im,(270-im.width*k)/2,(480-im.height*k)/2,im.width*k,im.height*k);backdrops.set(im,b);}ctx.drawImage(b,0,0,W,H);
 const g=ctx.createLinearGradient(0,0,0,H);g.addColorStop(0,'#070e1be8');g.addColorStop(.42,'#0b13222d');g.addColorStop(1,'#070e1bf2');ctx.fillStyle=g;ctx.fillRect(0,0,W,H);
 const t=ease(progress),zoom=1+.042*t;
 if(detail&&!rich){
   ctx.save();ctx.beginPath();ctx.rect(36,450,1008,990);ctx.clip();cover(im,36,450,1008,990,1.03+.12*t);ctx.restore();
 }else{
   ctx.save();ctx.shadowColor='#000b';ctx.shadowBlur=35;contain(im,52,410,976,1110,zoom);ctx.restore();
 }
 ctx.fillStyle='#e8b969';ctx.fillRect(350,205,380,3);text(caption.headline,540,290,70,'#f7d38f');text(caption.caption,540,1630,48,'#fff3de');ctx.fillStyle='#e8b969';ctx.fillRect(345,1703,390,3);text(caption.cta,540,1770,47,'#ffd493');
}
function drawTimeline(images,plan,time,duration){
 const count=Math.max(3,images.length+1),s=duration/count,n=Math.min(count-1,Math.floor(time/s)),u=clamp((time-n*s)/s,0,1);
 const index=images.length===1?0:Math.min(images.length-1,n);
 const detail=images.length===1&&n===1;
 frameFor(images[index],plan,u,plan.rich[index],detail);
 // 0.25 sec cinematic fade-in/out, no complete blank intervals between images.
 const fade=Math.min(1,time/.27,(duration-time)/.33);if(fade<1){ctx.fillStyle='rgba(6,11,20,'+(1-fade)+')';ctx.fillRect(0,0,W,H);}
}
async function encode(images,plan,mix,duration,id,ac){
 const formats=['video/mp4;codecs=avc1.420028,mp4a.40.2','video/mp4','video/webm;codecs=vp9,opus','video/webm;codecs=vp8,opus','video/webm'];
 const mime=formats.find(x=>MediaRecorder.isTypeSupported(x));if(!mime)throw Error('المتصفح لا يدعم تصدير الفيديو.');
 if(ac.state!=='running')await ac.resume();if(ac.state!=='running')throw Error('المتصفح أوقف الصوت.');
 const dest=ac.createMediaStreamDestination(),source=ac.createBufferSource();source.buffer=mix;source.connect(dest);
 $('placeholder').hidden=true;canvas.hidden=false;drawTimeline(images,plan,0,duration);
 const vs=canvas.captureStream(FPS);stream=new MediaStream([...vs.getVideoTracks(),...dest.stream.getAudioTracks()]);
 recorder=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:6500000,audioBitsPerSecond:160000});
 const blobs=[];let stopped=false,actual=recorder.mimeType;
 const promise=new Promise((resolve,reject)=>{recorder.ondataavailable=e=>{if(e.data.size)blobs.push(e.data);};recorder.onerror=e=>reject(e.error||Error('Export error'));recorder.onstop=()=>{stopped=true;resolve(new Blob(blobs,{type:actual.split(';')[0]}));};});
 recorder.start(400);const started=performance.now();source.start(ac.currentTime+.03);
 await new Promise((resolve,reject)=>{const loop=()=>{if(id!==generation){reject(Error('CANCELLED'));return;}const t=(performance.now()-started)/1000;drawTimeline(images,plan,Math.min(duration,t),duration);status('تصدير الفيديو '+Math.floor(Math.min(1,t/duration)*100)+'%',78+Math.min(1,t/duration)*21,4);if(t<duration+.05&&!stopped)setTimeout(loop,Math.max(4,1000/FPS-(performance.now()-started-t*1000)));else resolve();};loop();});
 if(recorder.state!=='inactive')recorder.stop();const blob=await promise;source.disconnect();stream.getTracks().forEach(t=>t.stop());stream=null;recorder=null;
 if(blob.size<5000)throw Error('الفيديو المصدّر غير مكتمل.');
 return blob;
}
async function run(files){
 const id=++generation;release();if(renderUrl){URL.revokeObjectURL(renderUrl);renderUrl='';}
 thumbUrls.forEach(URL.revokeObjectURL);thumbUrls=[];$('thumbs').replaceChildren();$('error').textContent='';$('output').hidden=true;$('video').hidden=true;$('video').removeAttribute('src');canvas.hidden=true;$('placeholder').hidden=false;
 $('retry').hidden=true;$('cancel').hidden=false;$('images').disabled=true;
 let imgs=[];
 try{
  if(!window.MediaRecorder||!HTMLCanvasElement.prototype.captureStream||!window.OfflineAudioContext)throw Error('هذا المتصفح لا يدعم التوليد المحلي. استخدم Chrome أو Edge حديثاً.');
  if(files.length<1||files.length>8)throw Error('اختر من صورة واحدة إلى 8 صور.');
  if(files.some(f=>!['image/jpeg','image/png','image/webp'].includes(f.type)||f.size>12*1024*1024))throw Error('يجب أن تكون الصور JPG أو PNG أو WebP حتى 12 MB للصورة.');
  audioContext=new AudioContext();await audioContext.resume();check(id);
  for(const f of files){const im=await createImageBitmap(f);if(im.width*im.height>25e6){im.close();throw Error('دقة الصورة كبيرة جداً.');}imgs.push(im);
   const url=URL.createObjectURL(f);thumbUrls.push(url);const thumb=new Image();thumb.src=url;thumb.alt='صورة الإعلان';$('thumbs').appendChild(thumb);}
  status('قراءة الصور محليًا',5,0);const result=await readImages(imgs,id);check(id);
  status('تأليف السيناريو الإعلاني',35,1);const plan=planFromOCR(result);$('script').textContent=plan.chunks.join(' ')+(plan.detected?'':' · استخدمت نصًا عامًا لأن اسم المنتج لم يظهر بوضوح.');
  status('تهيئة محرك الصوت المحلي',40,2);const speech=await synthesize(plan.chunks,id);check(id);
  status('تصفية التنفس وضبط حيوية الصوت ومزج الموسيقى',70,3);const voice=joinVoice(speech.parts,speech.rate),duration=Math.max(10,Math.ceil((voice.length/speech.rate+1.8)*10)/10,Math.min(24,files.length*2.5+2));if(duration>48)throw Error('التعليق الصوتي أطول من المتوقع.');
  const mixed=await mixAudio(voice,speech.rate,duration);check(id);
  status('مونتاج الصور وتصدير الفيديو',78,4);const blob=await encode(imgs,plan,mixed,duration,id,audioContext);check(id);
  renderUrl=URL.createObjectURL(blob);const video=$('video');video.src=renderUrl;canvas.hidden=true;video.hidden=false;$('output').hidden=false;const dl=$('download');dl.href=renderUrl;dl.download='DubaiStudio-Noor-'+new Date().toISOString().replace(/[:.]/g,'-')+(blob.type==='video/mp4'?'.mp4':'.webm');$('meta').textContent='1080×1920 · '+duration.toFixed(1)+' ث · '+(blob.type==='video/mp4'?'MP4':'WebM');status('اكتمل الفيديو بالصوت والموسيقى',100,5);
 }catch(e){if(id===generation){error(e);status('لم يكتمل الإنتاج',0,-1);}}finally{imgs.forEach(im=>im.close());if(id===generation){release();$('images').disabled=false;$('cancel').hidden=true;$('retry').hidden=!selected.length;}}
}
$('images').addEventListener('change',()=>{selected=[...$('images').files];if(selected.length)run(selected);});
$('retry').addEventListener('click',()=>{if(selected.length)run(selected);});
