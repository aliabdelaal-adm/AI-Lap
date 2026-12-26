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
function resetOutput(){for(const url of outputURLs)URL.revokeObjectURL(url);outputURLs=[];$('video').pause();$('video').removeAttribute('src');$('video').load();$('video').hidden=true;$('canvas').hidden=true;$('empty').hidden=false;$('actions').hidden=true;$('result').hidden=true;$('ocr-panel').hidden=true;$('meta').textContent='إعلان عمودي مناسب للريلز والفيديوهات القصيرة';}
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
 if(busy)return;const c=document.createElement('canvas');c.width=900;c.height=1200;const d=c.getContext('2d');const bg=d.createLinearGradient(0,0,900,1200);bg.addColorStop(0,'#ddd4b4');bg.addColorStop(1,'#877254');d.fillStyle=bg;d.fillRect(0,0,900,1200);d.fillStyle='#908069';d.fillRect(0,930,900,270);d.fillStyle='rgba(30,20,10,.28)';d.beginPath();d.ellipse(475,975,255,52,0,0,Math.PI*2);d.fill();const glass=d.createLinearGradient(230,0,680,0);glass.addColorStop(0,'#76551b');glass.addColorStop(.3,'#f8c565');glass.addColorStop(.7,'#ad7325');glass.addColorStop(1,'#6f461a');d.fillStyle=glass;d.beginPath();d.roundRect(240,380,420,575,65);d.fill();d.fillStyle='#272a24';d.beginPath();d.roundRect(332,265,236,145,22);d.fill();d.fillStyle='#eee4cf';d.fillRect(250,538,400,290);d.fillStyle='#3b402d';d.textAlign='center';d.direction='rtl';d.fillStyle='#f3ead7';d.fillRect(0,0,900,225);d.fillStyle='#252b21';d.font='bold 75px Tahoma,Arial';d.fillText('بوكس ضيافة',450,142);d.font='bold 44px Tahoma,Arial';d.fillText('90 درهم',450,702);d.font='28px Tahoma,Arial';d.fillText('منتج تجريبي',450,763);await new Promise(resolve=>c.toBlob(async blob=>{if(blob)await loadPhoto(new File([blob],'demo-product.png',{type:'image/png'}));resolve()},'image/png'));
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
const norm=x=>String(x||'').normalize('NFKC').replace(/[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]/g,'').replace(/ـ/g,'').replace(/[أإآ]/g,'ا').replace(/ى/g,'ي').replace(/ة/g,'ه').replace(/[٠-٩]/g,d=>String('٠١٢٣٤٥٦٧٨٩'.indexOf(d))).replace(/[۰-۹]/g,d=>String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d))).trim();
let ocrWorker=null;
async function readAd(img){
 try{
 const root=new URL('vendor/ocr/',location.href);
 if(!window.Tesseract) await limited(scriptLoad(new URL('tesseract.min.js',root).href),30000,'تعذر تحميل OCR');
 if(!ocrWorker)ocrWorker=await limited(window.Tesseract.createWorker('ara',1,{workerPath:new URL('worker.min.js',root).href,corePath:new URL('core/',root).href,workerBlobURL:false,errorHandler:e=>console.warn("OCR worker",e),logger:m=>{if(m.status==='recognizing text')status('نور تقرأ كلمات الإعلان... '+Math.round(100*m.progress)+'%')} }),120000,'تعذر تشغيل OCR');
 await ocrWorker.setParameters({tessedit_pageseg_mode:'6',preserve_interword_spaces:'1'});
 const c=document.createElement('canvas'),scale=Math.min(2.5,1800/Math.max(img.naturalWidth,img.naturalHeight));c.width=Math.max(1,Math.round(img.naturalWidth*scale));c.height=Math.max(1,Math.round(img.naturalHeight*scale));const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);x.drawImage(img,0,0,c.width,c.height);
 const found=[];
 const scan=async(canvas)=>{
  const {data}=await limited(ocrWorker.recognize(canvas,undefined,{text:true,blocks:true}),120000,'تعذر إنهاء قراءة الصورة');
  let rows=[];for(const block of (data.blocks||[]))for(const par of (block.paragraphs||[]))for(const line of (par.lines||[]))rows.push({text:line.text?.trim()||'',confidence:Number(line.confidence)||0,words:(line.words||[]).map(w=>({text:w.text,confidence:w.confidence}))});
  if(!rows.length&&data.text)rows=data.text.split('\n').map(text=>({text:text.trim(),confidence:Number(data.confidence)||0,words:[]}));
  found.push(...rows.filter(l=>l.text));
 };
 await scan(c);
 const recognized=norm(found.filter(l=>l.confidence>=58).map(l=>l.text).join(' '));
 // Overlapping tiles make headlines and price badges easier to detect in dense ads.
 if(!products.some(([rx])=>rx.test(recognized))||!/درهم|aed/i.test(recognized)){
  for(const [from,to] of [[0,.57],[.43,1]]){
   const y=Math.floor(c.height*from),height=Math.ceil(c.height*to)-y;
   const tile=document.createElement('canvas');tile.width=c.width;tile.height=height;tile.getContext('2d').drawImage(c,0,y,c.width,height,0,0,c.width,height);
   try{await scan(tile)}catch(e){console.warn('Additional OCR pass unavailable',e);break}
  }
 }
 const merged=new Map();for(const row of found){const key=norm(row.text).replace(/\s/g,'');if(!merged.has(key)||merged.get(key).confidence<row.confidence)merged.set(key,row)}
 const rows=[...merged.values()],confidence=rows.length?rows.reduce((sum,r)=>sum+r.confidence,0)/rows.length:0;
 return {text:rows.map(r=>r.text).join('\n'),confidence,lines:rows};
 }catch(e){console.warn('OCR unavailable',e);if(ocrWorker){try{await ocrWorker.terminate()}catch{}ocrWorker=null}return {text:'',confidence:0,lines:[],error:true};}
}
const products=[
 [/مالح\s*(?:فيليه|فليه|فيلي)/,'مالح فيليه','مَالِح فِيلِيه','food'],
 [/مالح\s*(?:ال)?قباب/,'مالح القباب','مَالِح القَبَاب','food'],
 [/مالح\s*(?:ال)?كنعد/,'مالح الكنعد','مَالِح الكَنْعَد','food'],
 [/بوكس\s*ضيافه/,'بوكس ضيافة','بُوكْس ضِيَافَة','gift'],
 [/بوكس\s*هديه/,'بوكس هدية','بُوكْس هَدِيَّة','gift'],
 [/بوكس|بكج|صندوق\s*هديه/,'بوكس','بُوكْس','gift'],
 [/سحناه|سحنه/,'السحناه','السِّحْنَاه','food'],
 [/حبول/,'الحبول','الحُبُول','food'],
 [/نغر/,'النغر','النَّغَر','food'],
 [/هامور/,'الهامور','الهَامُور','food'],
 [/مالح/,'المالح','المَالِح','food'],
 [/عسل\s*سدر|سدر\s*جبلي/,'عسل سدر','عَسَل سِدْر','food'],
 [/عسل/,'العسل','العَسَل','food'],
 [/زيت\s*الزيتون/,'زيت الزيتون','زَيْت الزَّيْتُون','food'],
 [/نعيمي/,'النعيمي','النُّعَيْمِي','food'],
 [/ذبائح|ذبيحه/,'الذبيحة','الذَّبِيحَة','food'],
 [/بيض/,'البيض','البَيْض','food'],
 [/عطر|عطور/,'العطر','العِطْر','style'],
 [/قهوه/,'القهوة','القَهْوَة','food'],
 [/تمور|تمر/,'التمر','التَّمْر','food'],
 [/شوكولاته|شوكولا/,'الشوكولاتة','الشُّوكُولَاتَة','food'],
 [/حقيبه|شنطه/,'الحقيبة','الحَقِيبَة','style'],
 [/ساعه/,'الساعة','السَّاعَة','style']
];
function speakNumber(n){
 const u=['صِفْر','وَاحِد','اِثْنَيْن','ثَلَاثَة','أَرْبَعَة','خَمْسَة','سِتَّة','سَبْعَة','ثَمَانِيَة','تِسْعَة'];const ten=['عَشَرَة','إِحْدَعَش','اِثْنَعَش','ثَلَاثْتَعَش','أَرْبَعْتَعَش','خَمَسْتَعَش','سِتَّعَش','سَبْعْتَعَش','ثَمَنْتَعَش','تِسْعْتَعَش'];const tens=['','','عِشْرِين','ثَلَاثِين','أَرْبَعِين','خَمْسِين','سِتِّين','سَبْعِين','ثَمَانِين','تِسْعِين'];if(!Number.isInteger(n)||n<0||n>9999)return null;if(n<10)return u[n];if(n<20)return ten[n-10];if(n<100)return (n%10?u[n%10]+' وَ':'')+tens[Math.floor(n/10)];if(n<1000){const c=Math.floor(n/100);return (c===1?'مِيَّة':c===2?'مِيَّتَيْن':u[c]+' مِيَّة')+(n%100?' وَ'+speakNumber(n%100):'');}const k=Math.floor(n/1000);return (k===1?'أَلْف':k===2?'أَلْفَيْن':u[k]+' آلَاف')+(n%1000?' وَ'+speakNumber(n%1000):'');
}
function getPlan(label,ocr){
 const trusted=ocr.lines.filter(l=>l.confidence>=58);
 const text=norm(trusted.map(l=>l.text).join('\n'));const brand=/فاخر\s*من\s*الاخر|maleh\s*\.\s*vip/i.test(text);
 const hits=products.filter(([rx])=>rx.test(text));const product=hits[0]||null;
 const prices=[];for(const l of trusted){const t=norm(l.text);const m=t.match(/(?:^|[^0-9])([1-9][0-9]{0,3})\s*(?:درهم(?:ا|ات)?|د\s*\.\s*[اإ]|aed)(?![0-9])/i)||t.match(/(?:درهم|aed)\s*([1-9][0-9]{0,3})(?![0-9])/i);if(m&&!/خصم|%|بدل|سابق|قبل|\d[.,٫٬]\d/.test(t))prices.push(Number(m[1]));}
 // Common graphic layout: price number and currency are on successive lines, with no competing price.
 if(!prices.length)for(let i=0;i<trusted.length-1;i++){const a=norm(trusted[i].text),b=norm(trusted[i+1].text);if(/^\d{1,4}$/.test(a)&&/^(درهم|aed)$/i.test(b))prices.push(Number(a));}
 const unique=[...new Set(prices)];const price=unique.length===1&&unique[0]>0?unique[0]:null;
 const offer=/عرض|العروض|خصم|وفر|تخفيض/.test(text);
 const food=product?.[3]==='food'||/fish|salmon|trout|pizza|food|bread|cheeseburger/.test(label);
 const gift=product?.[3]==='gift';const style=product?.[3]==='style';const quote=trusted.filter(l=>l.confidence>=82&&/^[\p{Script=Arabic}\s،.!؟]+$/u.test(l.text)&&l.text.trim().split(/\s+/).length>=2&&l.text.length<=67&&!/درهم|خصم|عرض|اطلب|اتصل|الموقع|منتج تجريبي/.test(norm(l.text))).sort((a,b)=>b.confidence-a.confidence)[0]?.text.trim();const specificity=!!product||brand||!!quote||price!==null||offer;
 const name=product?.[1]||'';const say=product?.[2]||'';
 const brandScript=brand?' مِنْ فَاخِر مِنَ الآخِر':'';
 let scenes=[];
 if(product){scenes.push(['هَلَّا وَالله! شُوفُوا وِيَّاي هَالشَّي الحِلْو... '+say+brandScript+'.',name+(brand?' · فاخر من الآخر':'')]);}
 else if(brand){scenes.push(['هَلَّا وَالله! شُوفُوا هَالإِعْلَان مِنْ فَاخِر مِنَ الآخِر.','فاخر من الآخر']);}
 else if(quote){scenes.push(['هَلَّا وَالله! شُوفُوا مَعَاي... مَكْتُوب فِي هَالإِعْلَان: '+quote+'.',quote]);}
 else{scenes.push(['هَلَّا وَالله! خَلُّونِي أَرَاوِيكُمْ هَالتَّفَاصِيل الحِلْوَة.','شوفوا التفاصيل']);}
 if(gift)scenes.push(['عِنْدَكُمْ لَمَّة أَوْ مُنَاسَبَة؟ شُوفُوا هَالفِكْرَة، وَاخْتَارُوا اللِّي يُنَاسِبْكُمْ.','فكرة للّمّة والمناسبة']);
 else if(product&&/مالح/.test(name))scenes.push(['تَدْرُون شُو الحِلْو فِي اللَّمَّة؟ الأَكْلَات اللِّي تِذَكِّرْنَا بِطَعْم البَيْت.','طعم اللمة']);
 else if(food)scenes.push(['لَوْ خَاطِرْكُمْ فِي شَيْ يِحَلِّي اللَّمَّة، شُوفُوا التَّفَاصِيل وَاخْتَارُوا عَلَى ذَوْقْكُمْ.','لَمّة على ذوقكم']);
 else if(style)scenes.push(['أَجْمَل شَيْ، إِنَّكُمْ تِخْتَارُون اللِّي يُشْبِه ذَوْقْكُمْ.','أناقة على ذوقكم']);
 else scenes.push(['وَاللِّي يِعْيِبْنِي، إِنَّكُمْ تِقْدَرُون تِشُوفُون التَّفَاصِيل وَتِخْتَارُون بْرَاحَتْكُمْ.','اختياركم على ذوقكم']);
 if(price!==null&&speakNumber(price))scenes.push(['وَتَدْرُون بِكَم؟ ... '+speakNumber(price)+' دِرْهَم.','السعر المكتوب: '+price+' درهم']);
 else if(offer)scenes.push(['وَلَا تِنْسُون، شُوفُوا تَفَاصِيل العَرْض المَكْتُوب فِي الصُّورَة.','شوفوا تفاصيل العرض']);
 else scenes.push(['خُذُوا نَظْرَة عَلَى التَّفَاصِيل، وَقُولُوا لِي شُو رَايْكُمْ.','شو رايكم؟']);
 scenes.push([brand?'إِذَا عَيَبْكُمْ، دِشُّوا وَشُوفُوا التَّفَاصِيل عِنْد فَاخِر مِنَ الآخِر.':'إِذَا عَيَبْكُمْ، دِشُّوا وَشُوفُوا بَاقِي التَّفَاصِيل.','اكتشفوا المزيد']);
 return {type:specificity?'إعلان من محتوى الصورة':'إعلان عام — لم يظهر اسم موثوق',scenes,brand,name,price,offer,confidence:ocr.confidence};
}
let emiratiEngine;
async function loadEmirati(){
 if(emiratiEngine)return emiratiEngine;
 const base=new URL('vendor/',location.href);
 const piperCDN='https://cdn.jsdelivr.net/npm/@diffusionstudio/piper-wasm@1.0.0/build/';
 const ort=await limited(import('./vendor/ort/ort.wasm.min.mjs'),45000,'تعذر تحميل ONNX');
 ort.env.wasm.wasmPaths=new URL('ort/',base).href;ort.env.wasm.numThreads=1;
 if(!window.createPiperPhonemize)await limited(scriptLoad(piperCDN+'piper_phonemize.js'),45000,'تعذر تحميل معالج الحروف');
 let outputs=[];
 const phonemizer=await limited(window.createPiperPhonemize({print:line=>{try{outputs.push(JSON.parse(line))}catch{}},printErr:line=>console.debug('phonemizer',line),locateFile:f=>piperCDN+f}),90000,'تعذر تهيئة معالج النطق الإماراتي');
 const [cfg,weights]=await Promise.all([fetch(new URL('emirati/voice-config.txt',base)).then(r=>{if(!r.ok)throw Error('إعدادات الصوت غير متاحة');return r.json()}),fetch(new URL('emirati/voice.onnx',base),{signal:AbortSignal.timeout(150000)}).then(r=>{if(!r.ok)throw Error('أوزان الصوت غير متاحة');return r.arrayBuffer()})]);
 const session=await limited(ort.InferenceSession.create(weights,{executionProviders:['wasm']}),120000,'تعذر تشغيل نموذج صوت نور الإماراتي');
 emiratiEngine={rate:cfg.audio.sample_rate,async generate(text,index){
   outputs=[];const code=phonemizer.callMain(['--espeak_data','/espeak-ng-data','--language',cfg.espeak.voice,'--input',JSON.stringify([{text}])]);
   if(code!==0||!outputs.length)throw new Error('تعذر تحويل النص إلى أصوات الحروف');
   let ids=[];for(const row of outputs){if(Array.isArray(row.phoneme_ids))ids.push(...row.phoneme_ids);}
   if(!ids.length||ids.length>1600)throw Error('تسلسل نطق غير صالح');
   const speed=[1.02,1.08,1.12,1.04][index%4];const settings=cfg.inference||{};
   const feeds={input:new ort.Tensor('int64',BigInt64Array.from(ids,BigInt),[1,ids.length]),input_lengths:new ort.Tensor('int64',BigInt64Array.from([BigInt(ids.length)]),[1]),scales:new ort.Tensor('float32',Float32Array.from([settings.noise_scale??.667,speed,settings.noise_w??.8]),[3])};
   if(session.inputNames.includes('sid'))feeds.sid=new ort.Tensor('int64',BigInt64Array.from([0n]),[1]);
   const output=await limited(session.run(feeds),120000,'انتهت مهلة توليد الصوت');return {audio:output[session.outputNames[0]].data,sampleRate:cfg.audio.sample_rate};
 }};
 return emiratiEngine;
}
async function narration(plan){
 status('نور تُحمّل صوتها الإماراتي الأنثوي على جهازك…');
 const engine=await loadEmirati(),chunks=[];let rate=engine.rate;
 for(let i=0;i<plan.scenes.length;i++){
  progress(2,38+i*6,'نور تُلقي المشهد '+(i+1)+' من '+plan.scenes.length+' باللهجة الإماراتية…');
  const {audio:pcm,sampleRate}=await engine.generate(plan.scenes[i][0],i);
  if(!(pcm instanceof Float32Array)||sampleRate!==rate||pcm.length<rate*.25||pcm.length>rate*45||!pcm.every(Number.isFinite)||!pcm.some(s=>Math.abs(s)>.002))throw Error('لم يولّد نموذج نور الإماراتي صوتًا صالحًا');
  // Tighten long machine silences, keep short natural pauses and apply tiny fades at edit points.
  const amp=.006;let left=0,right=pcm.length-1;
  while(left<pcm.length-1&&Math.abs(pcm[left])<amp)left++;
  while(right>left&&Math.abs(pcm[right])<amp)right--;
  const start=Math.max(0,left-Math.round(rate*.08)),end=Math.min(pcm.length,right+Math.round(rate*.15));
  const clip=pcm.slice(start,end),fade=Math.min(Math.round(rate*.018),Math.floor(clip.length/2));
  for(let j=0;j<fade;j++){clip[j]*=j/fade;clip[clip.length-1-j]*=j/fade}chunks.push(clip);
 }
 const gaps=[.36,.46,.32,.27].map(x=>Math.round(x*rate));const lead=Math.round(rate*.24),tail=Math.round(rate*.48);
 const length=lead+tail+chunks.reduce((n,c,i)=>n+c.length+gaps[i],0);const pcm=new Float32Array(length);let peak=.001;for(const c of chunks)for(const v of c)peak=Math.max(peak,Math.abs(v));
 let pos=lead;const gain=Math.min(2.2,.89/peak),timeline=[];
 chunks.forEach((c,i)=>{const start=i===0?0:pos/rate;for(let j=0;j<c.length;j++)pcm[pos+j]=c[j]*gain;pos+=c.length+gaps[i];timeline.push({start,end:(i===chunks.length-1?length:pos)/rate,spoken:plan.scenes[i][0],caption:plan.scenes[i][1]})});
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
 if(!window.WebAssembly||!window.Worker)throw new Error('المتصفح لا يدعم الإنتاج المحلي؛ جرّب Chrome حديثًا.');
 ac=new (window.AudioContext||window.webkitAudioContext)();await ac.resume();
 progress(0,7,'نور تقرأ النص العربي والإنجليزي المطبوع على الإعلان…');const analysis=swatch(image);const ocr=await readAd(image);let plan=getPlan('',ocr);if(!plan.name&&!plan.brand)plan=getPlan(await detect(image),ocr);
 progress(1,25,'نور تكتب أربعة مشاهد باللهجة الإماراتية وفق المعلومات المقروءة…');$('ocr-panel').hidden=false;$('ocr-text').textContent=ocr.text.trim()||'لم يظهر نص قابل للقراءة بثقة.';$('ocr-info').textContent=[plan.brand?'العلامة: فاخر من الآخر':null,plan.name?'المنتج: '+plan.name:null,plan.price!==null?'السعر المكتوب: '+plan.price+' درهم':null,ocr.error?'تعذر تشغيل القراءة الآلية':('ثقة القراءة التقريبية: '+Math.round(ocr.confidence)+'%')].filter(Boolean).join(' · ');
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
