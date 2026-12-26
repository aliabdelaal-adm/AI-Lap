const $=id=>document.getElementById(id);
const cv=$('canvas'), ctx=cv.getContext('2d',{alpha:false});
const W=cv.width,H=cv.height, FPS=25;
let file=null, image=null, busy=false, photoURL=null, outputURLs=[], voiceModel=null;
const lines=[...$('stages').children];
function status(message){$('status').textContent=message}
function progress(stage,percent,message){
 lines.forEach((li,i)=>{li.className=i<stage?'done':i===stage?'active':'';li.firstChild.textContent=i<stage?'✓':String(i+1)});
 $('meter').style.width=percent+'%';$('meter').parentElement.setAttribute('aria-valuenow',String(percent));if(message)status(message);
}
function limited(promise, ms, label){let timeout; return Promise.race([promise,new Promise((_,reject)=>{timeout=setTimeout(()=>reject(new Error(label)),ms)})]).finally(()=>clearTimeout(timeout))}
function resetOutput(){for(const url of outputURLs)URL.revokeObjectURL(url);outputURLs=[];$('video').pause();$('video').removeAttribute('src');$('video').load();$('video').hidden=true;$('canvas').hidden=true;$('empty').hidden=false;$('actions').hidden=true;$('result').hidden=true;$('meta').textContent='إعلان عمودي مناسب للريلز والفيديوهات القصيرة';}
$('photo').addEventListener('change',e=>loadPhoto(e.target.files?.[0]));
async function loadPhoto(selected){
 if(busy||!selected)return;file=null;image=null;$('start').disabled=true;
 if(!/^image\/(jpeg|png|webp|avif)$/.test(selected.type)||selected.size>25*1024*1024){status('اختر صورة JPEG أو PNG أو WebP أو AVIF أقل من 25 ميجابايت.');return;}
 try{const url=URL.createObjectURL(selected);const img=new Image();img.src=url;try{await img.decode()}catch(e){URL.revokeObjectURL(url);throw e}
 if(!img.naturalWidth||!img.naturalHeight||img.naturalWidth*img.naturalHeight>60e6){URL.revokeObjectURL(url);throw new Error('الصورة كبيرة جدًا أو غير صالحة.')}
 if(photoURL)URL.revokeObjectURL(photoURL);photoURL=url;file=selected;image=img;$('thumb').src=url;$('thumb').hidden=false;$('pick').hidden=true;resetOutput();progress(-1,0,'الصورة جاهزة. اضغط بدء الإنتاج مرة واحدة.');$('start').disabled=false;$('start').textContent='ابدئي الإنتاج يا نور';
 }catch(e){status('تعذرت قراءة الصورة: '+e.message)}
}
$('demo').addEventListener('click',async()=>{
 if(busy)return;const c=document.createElement('canvas');c.width=900;c.height=1200;const d=c.getContext('2d');const bg=d.createLinearGradient(0,0,900,1200);bg.addColorStop(0,'#ddd4b4');bg.addColorStop(1,'#877254');d.fillStyle=bg;d.fillRect(0,0,900,1200);d.fillStyle='#908069';d.fillRect(0,930,900,270);d.fillStyle='rgba(30,20,10,.28)';d.beginPath();d.ellipse(475,975,255,52,0,0,Math.PI*2);d.fill();const glass=d.createLinearGradient(230,0,680,0);glass.addColorStop(0,'#76551b');glass.addColorStop(.3,'#f8c565');glass.addColorStop(.7,'#ad7325');glass.addColorStop(1,'#6f461a');d.fillStyle=glass;d.beginPath();d.roundRect(240,380,420,575,65);d.fill();d.fillStyle='#272a24';d.beginPath();d.roundRect(332,265,236,145,22);d.fill();d.fillStyle='#eee4cf';d.fillRect(250,538,400,290);d.fillStyle='#3b402d';d.textAlign='center';d.direction='rtl';d.font='bold 48px Tahoma,Arial';d.fillText('منتج تجريبي',450,658);d.font='26px Tahoma,Arial';d.fillText('صورة توضيحية للاختبار',450,726);await new Promise(resolve=>c.toBlob(async blob=>{if(blob)await loadPhoto(new File([blob],'demo-product.png',{type:'image/png'}));resolve()},'image/png'));
});
function swatch(img){
 const c=document.createElement('canvas');c.width=c.height=64;const x=c.getContext('2d',{willReadFrequently:true});x.drawImage(img,0,0,64,64);
 const d=x.getImageData(0,0,64,64).data;let total=0,s=[0,0,0],mx=0,my=0;
 for(let i=0;i<d.length;i+=4){let p=i/4,px=p%64,py=Math.floor(p/64),high=Math.max(...d.slice(i,i+3)),low=Math.min(...d.slice(i,i+3));const weight=(high-low)/255+.08;total+=weight;mx+=px*weight;my+=py*weight;for(let n=0;n<3;n++)s[n]+=d[i+n]*weight;}
 return {accent:s.map(v=>Math.round(v/total*.55+100)),focusX:Math.max(.25,Math.min(.75,mx/total/63)),focusY:Math.max(.25,Math.min(.75,my/total/63))};
}
let classifier;
function scriptLoad(src){return new Promise((res,rej)=>{const s=document.createElement('script');s.src=src;s.crossOrigin='anonymous';s.onload=res;s.onerror=()=>{s.remove();rej(new Error('Model asset failed'))};document.head.append(s)})}
async function detect(img){
 try{
 if(!classifier)classifier=(async()=>{await scriptLoad('https://cdn.jsdelivr.net/npm/@tensorflow/tfjs@4.22.0/dist/tf.min.js');await scriptLoad('https://cdn.jsdelivr.net/npm/@tensorflow-models/mobilenet@2.1.1/dist/mobilenet.min.js');await window.tf.ready();return window.mobilenet.load({version:2,alpha:1})})();
 const model=await limited(classifier,45000,'image model timeout');
 const predictions=await limited(model.classify(img,3),15000,'classification timeout');
 return predictions[0]?.probability>=.55?predictions[0].className.toLowerCase():'';
 }catch(e){classifier=null;console.warn('Visual classification unavailable; conservative general storyboard.',e);return ''}
}
const plans={
 general:[['لَحْظَةٌ تَسْتَحِقُّ انْتِبَاهَكَ.','لحظة تستحق انتباهك'],['اِكْتَشِفِ التَّفَاصِيلَ، وَتَأَمَّلِ الصُّورَةَ عَنْ قُرْبٍ.','التفاصيل تصنع الفرق'],['اِخْتَرْ مَا يُنَاسِبُ ذَوْقَكَ.','اختيار يعبر عنك'],['تَعَرَّفْ عَلَيْهِ الْآنَ.','اكتشف المزيد']],
 food:[['تَفَاصِيلٌ تَفْتَحُ الشَّهِيَّةَ.','مذاق يستحق الاكتشاف'],['تَأَمَّلِ الْأَلْوَانَ وَاخْتَرْ مَا يُنَاسِبُ ذَوْقَكَ.','التفاصيل أمامك'],['اِجْعَلْ لَحْظَتَكَ أَجْمَلَ.','لحظة بطعم مختلف'],['اِكْتَشِفِ الْمَزِيدَ الْآنَ.','اكتشف المزيد']],
 style:[['لِذَوْقِكَ حِكَايَةٌ خَاصَّةٌ.','أناقة التفاصيل'],['تَأَمَّلِ التَّصْمِيمَ، وَاكْتَشِفِ التَّفَاصِيلَ.','تصميم يلفت النظر'],['اِخْتَرْ مَا يُعَبِّرُ عَنْكَ.','اختيارك، أسلوبك'],['تَعَرَّفْ عَلَيْهِ الْآنَ.','اكتشف المزيد']]
};
function getPlan(label){
 if(/salmon|trout|fish|food|pizza|fruit|orange|lemon|banana|apple|strawberry|bread|cake|ice cream|sandwich|cheeseburger/.test(label))return {type:'طعام أو منتج غذائي (تصنيف تقريبي)',scenes:plans.food};
 if(/handbag|purse|shoe|sandal|watch|sunglass|necklace|dress|suit|jacket/.test(label))return {type:'أزياء أو إكسسوارات (تصنيف تقريبي)',scenes:plans.style};
 return {type:'إعلان عام — دون افتراض اسم أو مزايا المنتج',scenes:plans.general};
}
async function narration(plan){
 status('نور تُحمّل نموذج الصوت الأنثوي العربي على جهازك للمرة الأولى…');
 if(!voiceModel){
 const {NabraTTS}=await limited(import('./vendor/nabra.browser.mjs'),45000,'تعذر تحميل مكتبة الصوت');
 voiceModel=await limited(NabraTTS.load({device:'wasm',dtype:'fp32',numThreads:1,revision:"bbac0f1e6b001bfae89871be366a4b000180deb2",modelUrl:new URL("vendor/model.onnx",location.href).href,voiceUrl:new URL("vendor/af_msa.bin",location.href).href,wasmPaths:new URL("vendor/ort/",location.href).href,onProgress:({loaded,total})=>{if(total)status('تحميل ملفات نموذج نور: '+Math.round(100*loaded/total)+'% …')}}),180000,'انتهت مهلة تحميل النموذج الصوتي');
 }
 const chunks=[];let rate=0;
 for(let i=0;i<plan.scenes.length;i++){
 progress(2,36+i*7,'نور تولّد التعليق الصوتي للمشهد '+(i+1)+' من '+plan.scenes.length+'…');
 const answer=await limited(voiceModel.generate(plan.scenes[i][0]),75000,'انتهت مهلة توليد الصوت');
 const pcm=answer.audio,sampleRate=answer.sampleRate;
 if(!(pcm instanceof Float32Array)||!Number.isFinite(sampleRate)||sampleRate<=0||pcm.length<sampleRate*.25||pcm.length>sampleRate*35||!pcm.every(Number.isFinite)||!pcm.some(s=>Math.abs(s)>.002))throw new Error('لم يُنتج النموذج صوتًا صالحًا.');
 if(rate&&rate!==sampleRate)throw new Error('تغير معدل عينات الصوت');rate=sampleRate;chunks.push(pcm);
 }
 const gap=Math.round(rate*.23),lead=Math.round(rate*.25),tail=Math.round(rate*.6);
 const length=lead+chunks.reduce((s,c)=>s+c.length+gap,0)+tail, pcm=new Float32Array(length);
 let pos=lead;const timeline=[];
 let peak=.001;for(const c of chunks)for(const s of c)peak=Math.max(peak,Math.abs(s));
 const gain=Math.min(2.5,.91/peak);
 chunks.forEach((c,i)=>{const start=i===0?0:(pos/rate);for(let j=0;j<c.length;j++)pcm[pos+j]=c[j]*gain;pos+=c.length+gap;timeline.push({start,end:(i===chunks.length-1?length:pos)/rate,spoken:plan.scenes[i][0],caption:plan.scenes[i][1]})});
 return {pcm,rate,timeline};
}
function wavBlob(pcm,rate){const bytes=new ArrayBuffer(44+pcm.length*2),v=new DataView(bytes);let put=(offset,s)=>{for(let i=0;i<s.length;i++)v.setUint8(offset+i,s.charCodeAt(i))};put(0,'RIFF');v.setUint32(4,36+pcm.length*2,true);put(8,'WAVE');put(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);put(36,'data');v.setUint32(40,pcm.length*2,true);for(let i=0;i<pcm.length;i++)v.setInt16(44+i*2,Math.max(-1,Math.min(1,pcm[i]))*32767,true);return new Blob([bytes],{type:'audio/wav'})}
function rect(x,y,w,h,r){ctx.beginPath();ctx.roundRect(x,y,w,h,r)}
function drawPhoto(img,x,y,w,h,fit,zoom,focusX=.5,focusY=.5,target=ctx){
 const ratio=fit==='contain'?Math.min(w/img.naturalWidth,h/img.naturalHeight):Math.max(w/img.naturalWidth,h/img.naturalHeight);
 const iw=img.naturalWidth*ratio*zoom,ih=img.naturalHeight*ratio*zoom;
 target.drawImage(img,x+(w-iw)*focusX,y+(h-ih)*focusY,iw,ih);
}
function prepareVisual(img){
 const bg=document.createElement('canvas');bg.width=180;bg.height=320;const b=bg.getContext('2d',{alpha:false});b.fillStyle='#101820';b.fillRect(0,0,180,320);b.save();b.globalAlpha=.36;b.filter='blur(11px) saturate(0.8)';drawPhoto(img,-23,-23,226,366,'cover',1.13,.5,.5,b);b.restore();
 const base=b.createLinearGradient(0,0,180,320);base.addColorStop(0,'rgba(9,16,24,.6)');base.addColorStop(.6,'rgba(9,16,24,.14)');base.addColorStop(1,'rgba(8,13,19,.9)');b.fillStyle=base;b.fillRect(0,0,180,320);
 const plate=document.createElement('canvas');plate.width=157;plate.height=171;const p=plate.getContext('2d',{alpha:false});p.fillStyle='#17212b';p.fillRect(0,0,157,171);p.globalAlpha=.30;p.filter='blur(7px)';drawPhoto(img,-5,-5,167,181,'cover',1.12,.5,.5,p);
 return {bg,plate};
}
function paint(img,analysis,timeline,time,visual){
 const i=Math.max(0,timeline.findIndex(s=>time<s.end));const scene=timeline[i]||timeline[timeline.length-1];
 const t=Math.max(0,Math.min(1,(time-scene.start)/Math.max(.1,scene.end-scene.start))),ease=t*t*(3-2*t);
 const c='rgb('+analysis.accent.join(',')+')';
 ctx.drawImage(visual.bg,0,0,W,H);
 // Alternate full-product and detail crops, with eased camera travel.
 const detail=i===1, frame={x:46,y:detail?183:190,w:628,h:detail?685:660};
 ctx.save();rect(frame.x,frame.y,frame.w,frame.h,27);ctx.clip();ctx.fillStyle='#17212b';ctx.fillRect(frame.x,frame.y,frame.w,frame.h);
 ctx.drawImage(visual.plate,frame.x,frame.y,frame.w,frame.h);
 const inset=detail?0:18;
 drawPhoto(img,frame.x+inset,frame.y+inset,frame.w-2*inset,frame.h-2*inset,detail?'cover':'contain',detail?1.04+.14*ease:.95+.055*ease,detail?analysis.focusX:.5,detail?analysis.focusY:.5);ctx.restore();
 ctx.strokeStyle='rgba(255,255,255,.22)';ctx.lineWidth=2;rect(frame.x,frame.y,frame.w,frame.h,27);ctx.stroke();
 ctx.fillStyle=c;ctx.fillRect(51,82,62,5);ctx.textAlign='right';ctx.direction='rtl';ctx.fillStyle='#e6e8e9';ctx.font='bold 26px Tahoma,Arial,sans-serif';ctx.fillText('دبي استوديو',670,86);
 ctx.textAlign='center';ctx.fillStyle=c;ctx.font='bold 24px Tahoma,Arial,sans-serif';ctx.fillText(i===3?'اختر ما يناسبك':'اكتشف التفاصيل',W/2,925);
 ctx.save();ctx.translate(0,Math.max(0,16-110*t));ctx.globalAlpha=Math.min(1,.4+t*5);ctx.fillStyle='#fff';ctx.font='bold 49px Tahoma,Arial,sans-serif';ctx.fillText(scene.caption,W/2,1001,W-90);ctx.restore();
 if(i===3){ctx.fillStyle=c;rect(225,1080,270,64,32);ctx.fill();ctx.fillStyle='#17212b';ctx.font='bold 25px Tahoma,Arial,sans-serif';ctx.fillText('تعرّف عليه الآن',W/2,1121)}else{ctx.fillStyle='#b9c5cf';ctx.font='23px Tahoma,Arial,sans-serif';ctx.fillText('تفاصيل الصورة كما هي',W/2,1115)}
 ctx.direction='ltr';timeline.forEach((s,j)=>{ctx.fillStyle=j<=i?c:'#4d5860';ctx.fillRect(46+j*159,1212,151,5)});
 const fade=Math.max(0,1-t*11,1-(1-t)*13);if(fade>0){ctx.fillStyle='rgba(9,15,22,'+(fade*.27)+')';ctx.fillRect(0,0,W,H)}
}
function selectMime(){for(const m of ['video/mp4;codecs="avc1.42001f,mp4a.40.2"','video/mp4','video/webm;codecs=vp9,opus','video/webm;codecs=vp8,opus','video/webm'])if(MediaRecorder.isTypeSupported(m))return m;throw new Error('المتصفح لا يدعم تسجيل الفيديو بالصوت. جرّب Chrome أو Edge حديثًا.')}
async function render(img,analysis,narr,ac){
 if(document.visibilityState!=='visible')throw new Error('أبقِ تبويب الإنتاج مفتوحًا ونشطًا.');
 await ac.resume();const source=ac.createBufferSource(), buffer=ac.createBuffer(1,narr.pcm.length,narr.rate);buffer.copyToChannel(narr.pcm,0);
 source.buffer=buffer;const dest=ac.createMediaStreamDestination();source.connect(dest);
 const stream=cv.captureStream(FPS);for(const t of dest.stream.getAudioTracks())stream.addTrack(t);
 const visual=prepareVisual(img);const mime=selectMime(),rec=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:5000000,audioBitsPerSecond:128000});
 const chunks=[];let raf=null,hidden=false,started=false;
 const visibility=()=>{if(document.hidden)hidden=true};document.addEventListener('visibilitychange',visibility);
 try{paint(img,analysis,narr.timeline,0,visual);$('empty').hidden=true;cv.hidden=false;
 const recorded=new Promise((resolve,reject)=>{rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};rec.onerror=e=>reject(e.error||new Error('تعذر التسجيل'));rec.onstop=()=>resolve(new Blob(chunks,{type:rec.mimeType||mime}))});
 const duration=buffer.duration;let lastFrame=-1;rec.start(400);const origin=ac.currentTime+.15;source.start(origin);started=true;
 await new Promise((resolve,reject)=>{let tick=()=>{if(hidden){reject(new Error('توقف التصدير لأن التبويب لم يعد نشطًا. أعد المحاولة.'));return}
 const t=Math.max(0,ac.currentTime-origin);const frame=Math.floor(t*FPS);if(frame!==lastFrame){lastFrame=frame;paint(img,analysis,narr.timeline,Math.min(t,duration-.01),visual);if(frame%5===0)progress(3,64+Math.round(30*Math.min(1,t/duration)),'نور تحرّك المشاهد وتزامن الصوت… '+Math.min(100,Math.round(100*t/duration))+'%');}if(t>=duration+.07)resolve();else raf=requestAnimationFrame(tick)};raf=requestAnimationFrame(tick)});
 rec.stop();const blob=await limited(recorded,20000,'تعذر إنهاء الفيديو');if(blob.size<1000)throw new Error('ملف الفيديو فارغ');return {blob,mime:rec.mimeType||mime};
 }finally{if(raf)cancelAnimationFrame(raf);document.removeEventListener('visibilitychange',visibility);if(rec.state!=='inactive')rec.stop();if(started)try{source.stop()}catch{}source.disconnect();stream.getTracks().forEach(t=>t.stop());}
}
async function renderFixed(img,analysis,narr){
 const duration=narr.pcm.length/narr.rate,frames=Math.ceil(duration*FPS), visual=prepareVisual(img);
 const {FFmpeg}=await limited(import('./vendor/ffmpeg/index.js'),30000,'تعذر تحميل واجهة الترميز');
 const ff=new FFmpeg();let coreURL=null,wasmURL=null,loaded=false;
 const cdn='https://cdn.jsdelivr.net/npm/@ffmpeg/core@0.12.10/dist/esm/';
 async function blobURL(name,type){const r=await fetch(cdn+name,{signal:AbortSignal.timeout(120000)});if(!r.ok)throw new Error('ملف ترميز غير متاح: '+name);return URL.createObjectURL(new Blob([await r.arrayBuffer()],{type}));}
 try {
   progress(3,64,'تحميل محرك الترميز الثابت للمرة الأولى (ملفات عامة فقط)…');
   [coreURL,wasmURL]=await Promise.all([blobURL('ffmpeg-core.js','text/javascript'),blobURL('ffmpeg-core.wasm','application/wasm')]);
   await limited(ff.load({coreURL,wasmURL}),90000,'تعذر تشغيل محرك الترميز');loaded=true;
   $('empty').hidden=true;cv.hidden=false;
   // Render every frame independently rather than recording the realtime screen.
   // Even a slow CPU therefore creates a fixed 25fps output without frame drops.
   for(let i=0;i<frames;i++){
     paint(img,analysis,narr.timeline,Math.min(i/FPS,duration-.001),visual);
     const jpeg=await new Promise((resolve,reject)=>cv.toBlob(b=>b?resolve(b):reject(new Error('تعذر رسم الإطار')),'image/jpeg',.92));
     await ff.writeFile('frame'+String(i).padStart(5,'0')+'.jpg',new Uint8Array(await jpeg.arrayBuffer()));
     if(i%5===0)progress(3,64+Math.round(23*i/frames),'تركيب الإطارات الدقيقة '+(i+1)+' / '+frames+'…');
   }
   await ff.writeFile('voice.wav',new Uint8Array(await wavBlob(narr.pcm,narr.rate).arrayBuffer()));
   progress(4,88,'ترميز MP4 بجودة H.264 وصوت AAC…');
   ff.on('progress',({progress:p})=>{if(Number.isFinite(p))progress(4,88+Math.round(10*Math.max(0,Math.min(1,p))),'تجهيز MP4 … '+Math.round(100*Math.max(0,Math.min(1,p)))+'%')});
   const code=await limited(ff.exec(['-framerate',String(FPS),'-i','frame%05d.jpg','-i','voice.wav','-c:v','libx264','-preset','ultrafast','-crf','20','-pix_fmt','yuv420p','-r',String(FPS),'-threads','1','-c:a','aac','-b:a','128k','-movflags','+faststart','-t',duration.toFixed(3),'output.mp4']),240000,'انتهت مهلة ترميز الفيديو');
   if(code!==0)throw new Error('تعذر ترميز H.264/AAC (الرمز '+code+')');
   const bytes=await ff.readFile('output.mp4');if(!(bytes instanceof Uint8Array)||bytes.length<1000)throw new Error('ملف التصدير فارغ');
   return {blob:new Blob([bytes],{type:'video/mp4'}),mime:'video/mp4',fixed:true};
 } finally {
   try{ff.terminate()}catch{};if(coreURL)URL.revokeObjectURL(coreURL);if(wasmURL)URL.revokeObjectURL(wasmURL);
 }
}

$('start').addEventListener('click',async()=>{
 if(busy||!image||!file)return;busy=true;$('start').disabled=true;$('photo').disabled=true;$('demo').disabled=true;resetOutput();let ac;
 try{
 if(!window.MediaRecorder||!cv.captureStream)throw new Error('المتصفح لا يدعم الإنتاج المحلي؛ جرّب Chrome حديثًا.');
 ac=new (window.AudioContext||window.webkitAudioContext)();await ac.resume();
 progress(0,7,'نور تحلل الألوان والتكوين وتحاول التعرف على نوع المنتج…');const analysis=swatch(image);const label=await detect(image);
 progress(1,25,'نور تختار أسلوب الإعلان وتكتب أربعة مشاهد…');const plan=getPlan(label);
 $('script').textContent=plan.scenes.map(s=>s[0]).join(' ');$('result').hidden=false;
 progress(2,33,'نور تبدأ توليد الصوت…');const narr=await narration(plan);
 const list=$('scenes');list.replaceChildren();for(const s of narr.timeline){const li=document.createElement('div'),title=document.createElement('strong'),time=document.createElement('span');title.textContent=s.caption;time.textContent=(s.end-s.start).toFixed(1)+' ث';li.append(title,time);list.append(li)}
 progress(3,64,'تركيب الصورة والصوت…');let result;try{result=await renderFixed(image,analysis,narr)}catch(error){console.warn('Fixed-frame encoder unavailable; using realtime browser encoder.',error);status('تعذر الترميز الثابت؛ جاري محاولة التصدير بترميز المتصفح.');result=await render(image,analysis,narr,ac)}
 progress(4,96,'تجهيز ملف الفيديو والصوت للتحميل…');
 const ext=result.mime.includes('mp4')?'mp4':'webm';const url=URL.createObjectURL(result.blob),audioURL=URL.createObjectURL(wavBlob(narr.pcm,narr.rate));outputURLs.push(url,audioURL);
 $('download').href=url;$('download').download='dubai-studio-noor.'+ext;$('voice').href=audioURL;$('voice').download='noor-voice.wav';$('video').src=url;$('video').hidden=false;cv.hidden=true;$('actions').hidden=false;
 $('meta').textContent=plan.type+' · '+(narr.pcm.length/narr.rate).toFixed(1)+' ث · '+ext.toUpperCase()+' · 720 × 1280 · '+(result.fixed?'25 fps · H.264/AAC':'ترميز المتصفح — قد تختلف السلاسة والتوافق');
 progress(5,100,result.fixed?'اكتمل إنتاج الفيديو بترميز H.264/AAC ومعدل 25 إطارًا في الثانية. لم تُستخدم خدمة توليد مدفوعة.':'اكتمل الإنتاج بترميز المتصفح الاحتياطي. قد تقل السلاسة والتوافق على بعض المنصات.');
 }catch(e){console.error(e);status('لم يكتمل الإنتاج: '+(e?.message||String(e))+' — يمكنك إعادة المحاولة.');$('start').textContent='إعادة المحاولة';}
 finally{if(ac)try{await ac.close()}catch{}busy=false;$('photo').disabled=false;$('demo').disabled=false;$('start').disabled=false;}
});
