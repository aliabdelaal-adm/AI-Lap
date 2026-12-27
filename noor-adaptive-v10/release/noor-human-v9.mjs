// Genuine human recordings: full transcript matching, no generated speech.
export const RATE=24000;
const MAX=60;
export function normalize(s){return String(s||'').normalize('NFKC').replace(/[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06edـ]/g,'').replace(/[أإآ]/g,'ا').replace(/ى/g,'ي').replace(/ة/g,'ه').replace(/[٠-٩]/g,d=>'٠١٢٣٤٥٦٧٨٩'.indexOf(d)).replace(/[۰-۹]/g,d=>'۰۱۲۳۴۵۶۷۸۹'.indexOf(d)).replace(/[^\p{L}\p{N}]+/gu,' ').trim().toLowerCase();}
const words=s=>normalize(s).split(' ').filter(Boolean);
const has=(s,t)=>!!normalize(t)&&(' '+normalize(s)+' ').includes(' '+normalize(t)+' ');
// Typography and line wrapping may change, but prices, currencies, quantities,
// identifiers and all spoken words must remain the same and in the same order.
export function exactKey(value){
 return String(value||'').normalize('NFKC')
 .replace(/[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06edـ]/g,'')
 .replace(/[٠-٩]/g,d=>String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)))
 .replace(/[۰-۹]/g,d=>String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d)))
 .replace(/[٫]/g,'.').replace(/[٪]/g,'%')
 .replace(/[\u200b-\u200f\u202a-\u202e\u2066-\u2069]/g,'')
 .replace(/[!?؟؛;]/g,' ').replace(/(?<!\d)،|،(?!\d)/g,' ')
 .replace(/(?<![\p{L}\p{N}])[.]+|[.]+(?![\p{L}\p{N}])/gu,' ')
 .replace(/\s+/g,' ').trim().toLowerCase();
}
export const completeRecord=r=>r?.kind==='full'&&r.approved===true&&r.blob instanceof Blob&&r.blob.size>44&&typeof r.transcript==='string'&&!!exactKey(r.transcript);
export function sameImageRecord(items,imageKey){
 if(!imageKey)return null;
 return items.filter(r=>completeRecord(r)&&r.imageKey===imageKey).sort((a,b)=>Number(b.created||0)-Number(a.created||0))[0]||null;
}
function uniqueLines(lines) {
 const out=[],seen=new Set();
 for(const item of lines){
  const text=String(item.text||'').replace(/\s+/g,' ').trim(), key=exactKey(text);
  if(!key||seen.has(key))continue;
  seen.add(key);out.push({text,key,confidence:Number(item.confidence)||0});
 }
 return out;
}
// OCR passes over the same region can report duplicate or conflicting text.
export function mergeOCRRows(rows){
 const result=[],conflicts=[];
 const area=b=>Math.max(0,b.x1-b.x0)*Math.max(0,b.y1-b.y0);
 const overlap=(a,b)=>a&&b?Math.max(0,Math.min(a.x1,b.x1)-Math.max(a.x0,b.x0))*Math.max(0,Math.min(a.y1,b.y1)-Math.max(a.y0,b.y0))/Math.max(1,Math.min(area(a),area(b))):0;
 const compact=t=>exactKey(t).replace(/\s+/g,'');
 for(const row of rows){
  if(!exactKey(row.text))continue;
  const i=result.findIndex(x=>x.pass!==row.pass&&overlap(x.bbox,row.bbox)>.72&&Math.abs((x.bbox.y1+x.bbox.y0)-(row.bbox.y1+row.bbox.y0))<Math.max(x.bbox.y1-x.bbox.y0,row.bbox.y1-row.bbox.y0)*1.2);
  if(i<0){if(!row.bbox&&result.some(x=>exactKey(x.text)===exactKey(row.text)))continue;result.push(row);continue;}
  const first=result[i];
  if(compact(first.text)!==compact(row.text)){
   conflicts.push({first:first.text,second:row.text});
   // preserve a mixed reading as uncertain; don't silently approve it for another image
   if(row.confidence>first.confidence)result[i]={...row,confidence:Math.min(row.confidence,67)};
   else result[i]={...first,confidence:Math.min(first.confidence,67)};
  }else if(row.confidence>first.confidence+4||Math.abs(row.confidence-first.confidence)<=4&&exactKey(row.text).split(' ').length>exactKey(first.text).split(' ').length)result[i]=row;
 }
 result.sort((a,b)=>a.bbox&&b.bbox?(Math.abs(a.bbox.y0-b.bbox.y0)<Math.max(a.bbox.y1-a.bbox.y0,b.bbox.y1-b.bbox.y0)*.5?b.bbox.x1-a.bbox.x1:a.bbox.y0-b.bbox.y0):0);
 return {rows:result,conflicts};
}
export function buildReading(plan,ocr){
 const lines=(ocr?.lines||[]).map(line=>{
  let text=String(line.text||'').replace(/([\p{L}])([0-9٠-٩۰-۹])/gu,'$1 $2').replace(/([0-9٠-٩۰-۹])([\p{L}])/gu,'$1 $2');
  if(plan?.name&&normalize(text).replace(/ /g,'')===normalize(plan.name).replace(/ /g,''))text=plan.name;
  return {...line,text};
 });
 const all=uniqueLines(lines);
 const trusted=all.filter(l=>l.confidence>=68);
 const uncertain=all.filter(l=>l.confidence<68);
 // Prefer original text over generated product claims. Treat a detected price and unit as one phrase.
 const reading=[];
 for(let i=0;i<all.length;i++){
  const a=all[i],b=all[i+1];
  if(/^\d{1,4}$/.test(a.key)&&b&&/^(درهم|aed)$/i.test(b.key)){reading.push(a.text+' '+b.text);i++;}else reading.push(a.text);
 }
 const text=reading.map(s=>/[.!؟،؛]$/.test(s)?s:s+'.').join('\n');
 const required=reading.map(normalize);const trustedRequired=trusted.map(l=>l.key);
 return {text,required,trustedRequired,key:required.join(' | '),uncertain:uncertain.map(l=>l.text),wordCount:words(text).length,ready:trusted.length>0&&!ocr?.error,reviewRequired:uncertain.length>0||Boolean(ocr?.conflicts?.length)||Boolean(ocr?.coverageIncomplete)};
}
export function selectRecording(items,plan,reading){
 // SHA-256 of the identical source file retrieves the explicitly approved text
 // even if the OCR engine would read it differently on another run.
 const approved=sameImageRecord(items,reading.imageKey);if(approved)return approved;
 if(!reading.ready||reading.reviewRequired||!reading.required.length||!exactKey(reading.text))return null;
 const allowed=items.filter(r=>{
  if(!completeRecord(r)||exactKey(r.transcript)!==exactKey(reading.text))return false;
  if(plan.name&&r.product&&normalize(r.product)!==normalize(plan.name))return false;
  if(plan.brand&&r.brand&&normalize(r.brand)!==normalize('فاخر من الآخر'))return false;
  if(r.price!=null&&plan.price!=null&&Number(r.price)!==Number(plan.price))return false;
  if(r.offer&&!plan.offer)return false;
  return true;
 });
 return allowed.sort((a,b)=>Number(b.created||0)-Number(a.created||0))[0]||null;
}
function openDB(){return new Promise((resolve,reject)=>{const req=indexedDB.open('dubai-noor-original-recordings-v7',1);req.onupgradeneeded=()=>req.result.createObjectStore('clips',{keyPath:'id'});req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);req.onblocked=()=>reject(Error('مكتبة التسجيلات قيد الاستخدام'));});}
async function dbOp(mode,action){const db=await openDB();try{return await new Promise((resolve,reject)=>{const tx=db.transaction('clips',mode),req=action(tx.objectStore('clips'));tx.oncomplete=()=>resolve(req.result);tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error||Error('تعذر حفظ التسجيل'));});}finally{db.close();}}
async function records(){try{return await dbOp('readonly',s=>s.getAll());}catch(e){console.warn('Local human catalog unavailable',e);return [];}}
export async function approvedImage(imageKey){return sameImageRecord(await records(),imageKey);}
async function decode(bytes) {
 const ac=new OfflineAudioContext(1,RATE,RATE),b=await ac.decodeAudioData(bytes.slice(0));
 if(!b.length||b.duration<.6||b.duration>MAX)throw Error('مدة التسجيل المقبولة من 0.6 إلى 60 ثانية');
 const pcm=new Float32Array(b.length);for(let j=0;j<b.numberOfChannels;j++){const c=b.getChannelData(j);for(let i=0;i<c.length;i++)pcm[i]+=c[i]/b.numberOfChannels;}
 if(!pcm.every(Number.isFinite))throw Error('تعذر قراءة التسجيل');
 return pcm;
}
export function validateSpeech(pcm,rate,transcript) {
 let peak=0;for(const v of pcm)peak=Math.max(peak,Math.abs(v));
 if(peak<.005)throw Error('لا يوجد صوت مسموع في التسجيل');
 const win=Math.round(rate*.05), floor=Math.max(.003,peak*.018);
 let first=-1,last=-1,active=0,count=0;
 for(let i=0;i<pcm.length;i+=win){let n=Math.min(win,pcm.length-i),sum=0;for(let j=0;j<n;j++)sum+=pcm[i+j]*pcm[i+j];if(Math.sqrt(sum/n)>floor){if(first===-1)first=i;last=i+n;active+=n;}count+=n;}
 if(first<0||active<rate*.4)throw Error('التسجيل لا يحتوي صوتًا كافيًا.');
 const padding=Math.round(rate*.15),start=Math.max(0,first-padding),end=Math.min(pcm.length,last+padding);
 const activeDuration=(end-start)/rate, wordCount=words(transcript).length;
 if(wordCount<1||activeDuration<Math.max(.6,wordCount/5.0))throw Error('التسجيل أقصر من أن يقرأ النص الكامل طبيعيًا. أضف تسجيلًا يقرأ النص كله.');
 if(active/(end-start)<.28)throw Error('التسجيل يحتوي فترات صمت طويلة جدًا.');
 return {source:pcm.slice(start,end),duration:activeDuration,activeRatio:active/(end-start)};
}
function wavBlob(pcm,rate){const bytes=new Uint8Array(44+pcm.length*2),d=new DataView(bytes.buffer);for(const [s,o] of [['RIFF',0],['WAVE',8],['fmt ',12],['data',36]])for(let i=0;i<s.length;i++)bytes[o+i]=s.charCodeAt(i);d.setUint32(4,36+pcm.length*2,true);d.setUint32(16,16,true);d.setUint16(20,1,true);d.setUint16(22,1,true);d.setUint32(24,rate,true);d.setUint32(28,rate*2,true);d.setUint16(32,2,true);d.setUint16(34,16,true);d.setUint32(40,pcm.length*2,true);for(let i=0;i<pcm.length;i++)d.setInt16(44+i*2,Math.round(Math.max(-1,Math.min(1,pcm[i]))*32767),true);return new Blob([bytes],{type:'audio/wav'});}
export function buildTimeline(plan,reading,duration) {
 const lines=reading.text.split('\n').filter(Boolean), parts=Math.max(1,Math.min(4,lines.length));
 // Approximate visual timing by the number of words in consecutive blocks.
 // It is not word-level speech recognition; the source waveform itself remains uninterrupted.
 const blocks=Array.from({length:parts},(_,i)=>lines.slice(Math.floor(i*lines.length/parts),Math.floor((i+1)*lines.length/parts)).join(' '));
 const totals=blocks.map(s=>Math.max(1,words(s).length)),total=totals.reduce((a,b)=>a+b,0);let at=0;
 return blocks.map((spoken,i)=>{const start=at;at=i===parts-1?duration:at+duration*totals[i]/total;return {start,end:at,spoken,caption:spoken};});
}
export async function humanNarration(plan,reading,onStatus=()=>{}) {
 if(!reading.ready&&!reading.imageKey) return null;
 const match=selectRecording(await records(),plan,reading);
 if(!match)return null;
 onStatus('عُثر على تسجيل بشري كامل محفوظ؛ لن يُطلب تسجيل جديد. تجهيز الصوت الأصلي…');
 const decoded=await decode(await match.blob.arrayBuffer()),{source,duration}=validateSpeech(decoded,RATE,match.transcript);
 const lead=Math.round(RATE*.12),tail=Math.round(RATE*.18),pcm=new Float32Array(lead+source.length+tail);
 let peak=0;for(const v of source)peak=Math.max(peak,Math.abs(v));const gain=Math.min(1,.9/Math.max(peak,.001));
 for(let i=0;i<source.length;i++)pcm[lead+i]=source[i]*gain;
 return {pcm,rate:RATE,timeline:buildTimeline(plan,{...reading,text:match.transcript},pcm.length/RATE),selection:match,sourceDuration:duration,mode:'full'};
}
let current=null, recording=null, recordingUrl=null;
export function clearHumanReading(){
 current=null;recording=null;const $=id=>document.getElementById(id);const target=$('human-recording');if(target)target.hidden=true;if($('human-preview')){$('human-preview').hidden=true;$('human-preview').removeAttribute('src');}if(recordingUrl){URL.revokeObjectURL(recordingUrl);recordingUrl=null;}
}
export function setHumanReading(plan,reading){
 current={plan,reading};const $=id=>document.getElementById(id);
 $('human-recording').hidden=!reading.ready;
 $('human-transcript').value=reading.text;
 $('human-product').textContent=plan.name||'إعلان من الصورة';
 $('human-file').value='';$('human-rights').checked=false;
 $('human-message').textContent='';
 recording=null;
}
export function bindHumanCatalog(onApproved) {
 const $=id=>document.getElementById(id),msg=$('human-message'),list=$('human-list'),preview=$('human-preview');
 if(!msg||!list||!preview)return;
 const refresh=async()=>{const all=(await records()).filter(completeRecord);list.replaceChildren();$('human-count').textContent=all.length+' تسجيل كامل معتمد';$('catalog-export').disabled=!all.length;for(const item of all.sort((a,b)=>b.created-a.created)){
  const row=document.createElement('div'),label=document.createElement('span'),remove=document.createElement('button');
  label.textContent=(item.product||'تسجيل إعلان')+' · '+Number(item.duration||0).toFixed(1)+' ث — '+item.transcript.replace(/\s+/g,' ').slice(0,110);label.title=item.transcript;
  remove.type='button';remove.className='demo';remove.textContent='إزالة التسجيل';remove.style.margin='0';remove.addEventListener('click',async()=>{try{await dbOp('readwrite',s=>s.delete(item.id));await refresh();msg.textContent='أزيل التسجيل المعتمد من هذا المتصفح.';}catch(e){msg.textContent='تعذرت الإزالة.'}});
  const play=document.createElement('button');play.type='button';play.className='demo';play.textContent='استماع';play.style.margin='0';play.addEventListener('click',()=>{const a=new Audio(URL.createObjectURL(item.blob));a.addEventListener('ended',()=>URL.revokeObjectURL(a.src),{once:true});a.play().catch(()=>URL.revokeObjectURL(a.src));});row.append(label,play,remove);list.append(row);}if(!all.length){const p=document.createElement('p');p.className='note';p.textContent='لا توجد تسجيلات بشرية كاملة معتمدة في هذا المتصفح بعد.';list.append(p);}
 };
 function previewBlob(blob){if(recordingUrl)URL.revokeObjectURL(recordingUrl);recordingUrl=URL.createObjectURL(blob);preview.src=recordingUrl;preview.hidden=false;}
 $('human-file').addEventListener('change',()=>{const f=$('human-file').files?.[0];if(f){recording=f;previewBlob(f);msg.textContent='استمع للتسجيل وتأكد أنه يقرأ النص كاملاً دون توليد اصطناعي.';}});
 const catMsg=$('catalog-message'),catFile=$('catalog-audio'),catText=$('catalog-text'),catRights=$('catalog-rights'),catAdd=$('catalog-add');
 let catalogUrl=null;
 catFile.addEventListener('change',()=>{if(catalogUrl)URL.revokeObjectURL(catalogUrl);const f=catFile.files?.[0];const a=$('catalog-preview');a.hidden=!f;if(f){catalogUrl=URL.createObjectURL(f);a.src=catalogUrl;}else a.removeAttribute('src');});
 catAdd.addEventListener('click',async()=>{
  const f=catFile.files?.[0],transcript=catText.value.trim();
  if(!f||f.size>25*1024*1024||!transcript||!catRights.checked){catMsg.textContent='اختر تسجيلًا بشريًا موجودًا، وضع نصه الكامل وأكد الإذن والمطابقة.';return;}
  catAdd.disabled=true;
  try{
   const {source,duration}=validateSpeech(await decode(await f.arrayBuffer()),RATE,transcript);
   const existing=(await records()).find(r=>completeRecord(r)&&exactKey(r.transcript)===exactKey(transcript)&&r.duration===duration);
   if(existing){catMsg.textContent='هذا النص موجود بالفعل في المكتبة؛ يمكن استخدامه مباشرة.';}
   else{
    await dbOp('readwrite',s=>s.put({id:crypto.randomUUID(),kind:'full',approved:true,transcript,created:Date.now(),duration,product:'',brand:'',price:null,offer:false,blob:wavBlob(source,RATE)}));
    catMsg.textContent='أُضيف التسجيل البشري الموجود إلى المكتبة؛ سيُختار تلقائيًا عند مطابقة النص الكامل.';
   }
   catFile.value='';catText.value='';catRights.checked=false;$('catalog-preview').pause();$('catalog-preview').hidden=true;if(catalogUrl)URL.revokeObjectURL(catalogUrl);catalogUrl=null;await refresh();if(current)await onApproved?.();
  }catch(e){catMsg.textContent='تعذر حفظ التسجيل: '+(e.message||String(e));}finally{catAdd.disabled=false;}
 });
 // Portable private backup, kept on the user's device, not sent to the hosting server.
 const packLimit=75*1024*1024;
 const toBase64=async blob=>{const bytes=new Uint8Array(await blob.arrayBuffer());let str='';for(let i=0;i<bytes.length;i+=16384)str+=String.fromCharCode(...bytes.subarray(i,i+16384));return btoa(str)};
 $('catalog-export').addEventListener('click',async()=>{
  const btn=$('catalog-export');btn.disabled=true;
  try{
   const all=(await records()).filter(completeRecord);if(!all.length)throw Error('المكتبة فارغة');
   if(all.length>100||all.reduce((n,r)=>n+r.blob.size,0)>packLimit*.68)throw Error('المكتبة أكبر من حد ملف النقل الواحد');
   const clips=[];for(const r of all){const {blob,...meta}=r;clips.push({...meta,audio:await toBase64(blob)});}
   const url=URL.createObjectURL(new Blob([JSON.stringify({schema:'dubai-noor-human-catalog-v1',clips})],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='Noor-Human-Catalog.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);catMsg.textContent='تم تجهيز ملف مكتبة خاص قابل للاستيراد على جهاز آخر.';
  }catch(e){catMsg.textContent='تعذر التصدير: '+e.message;}finally{btn.disabled=false;}
 });
 $('catalog-import-add').addEventListener('click',async()=>{
  const f=$('catalog-import').files?.[0];const btn=$('catalog-import-add');
  if(!f||f.size>packLimit||!$('catalog-import-rights').checked){catMsg.textContent='اختر ملف مكتبة نور الخاص وأكد أن التسجيلات الأصلية مأذونة ومطابقة.';return;}
  btn.disabled=true;
  try{
   const pack=JSON.parse(await f.text());if(pack.schema!=='dubai-noor-human-catalog-v1'||!Array.isArray(pack.clips)||pack.clips.length<1||pack.clips.length>100)throw Error('ملف مكتبة غير صالح');
   const existing=await records(),valid=[];
   for(const r of pack.clips){
    if(r.kind!=='full'||r.approved!==true||typeof r.transcript!=='string'||r.transcript.length>4000||!exactKey(r.transcript)||typeof r.audio!=='string'||r.audio.length>10*1024*1024)throw Error('يوجد تسجيل غير صالح في المكتبة');
    const raw=Uint8Array.from(atob(r.audio),c=>c.charCodeAt(0));
    const v=validateSpeech(await decode(raw.buffer),RATE,r.transcript);
    if(existing.some(x=>completeRecord(x)&&exactKey(x.transcript)===exactKey(r.transcript)&&x.imageKey===r.imageKey&&Math.abs(x.duration-v.duration)<.05))continue;
    valid.push({id:crypto.randomUUID(),kind:'full',approved:true,transcript:r.transcript,product:typeof r.product==='string'?r.product.slice(0,200):'',brand:typeof r.brand==='string'?r.brand.slice(0,200):'',price:Number.isFinite(r.price)?r.price:null,offer:r.offer===true,imageKey:typeof r.imageKey==='string'&&/^[a-f0-9]{64}$/.test(r.imageKey)?r.imageKey:undefined,readingKey:typeof r.readingKey==='string'?r.readingKey.slice(0,12000):undefined,created:Date.now(),duration:v.duration,blob:wavBlob(v.source,RATE)});
   }
   const db=await openDB();try{await new Promise((resolve,reject)=>{const tx=db.transaction('clips','readwrite'),store=tx.objectStore('clips');for(const r of valid)store.put(r);tx.oncomplete=resolve;tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error||Error('تعذر الحفظ'));});}finally{db.close();}
   catMsg.textContent='استُورد '+valid.length+' تسجيل بشري؛ التسجيلات المتكررة لم تُضف مرة أخرى.';$('catalog-import').value='';$('catalog-import-rights').checked=false;await refresh();if(current)await onApproved?.();
  }catch(e){catMsg.textContent='لم تُستورد المكتبة: '+(e.message||String(e));}finally{btn.disabled=false;}
 });
 let rec=null,stream=null,timer=null;
 $('human-mic').addEventListener('click',async()=>{
  if(rec&&rec.state==='recording'){rec.stop();return;}
  if(!current?.reading.ready)return;
  try{
   stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:false},video:false});
   rec=new MediaRecorder(stream);const chunks=[];
   const stop=()=>{if(rec?.state==='recording')rec.stop();};
   rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
   const controls=['photo','demo','start'].map(id=>[$(id),$(id).disabled]);controls.forEach(([el])=>el.disabled=true);
   rec.onstop=()=>{clearTimeout(timer);stream?.getTracks().forEach(t=>t.stop());controls.forEach(([el,state])=>el.disabled=state);recording=new Blob(chunks,{type:rec.mimeType||'audio/webm'});previewBlob(recording);$('human-mic').textContent='تسجيل بشري بالميكروفون';$('human-add').disabled=false;msg.textContent='انتهى تسجيل الميكروفون؛ استمع ثم اعتمد التسجيل إذا كان يقرأ النص كاملًا.';};
   rec.start();timer=setTimeout(stop,60000);$('human-mic').textContent='إيقاف التسجيل';$('human-add').disabled=true;msg.textContent='جاري تسجيل الصوت البشري — اقرأ النص الظاهر كاملًا، ثم اضغط إيقاف.';
  }catch(e){stream?.getTracks().forEach(t=>t.stop());msg.textContent='لم يتاح الميكروفون؛ يمكنك استيراد ملف بشري موجود.';}
 });
 $('human-add').addEventListener('click',async()=>{
  const snapshot=current;const verifiedText=$('human-transcript').value.trim();
  if(!snapshot?.reading.ready||!verifiedText||!recording||!recording.size||recording.size>25*1024*1024||!$('human-rights').checked){msg.textContent='اختر تسجيلًا بشريًا كاملًا أو سجّله، واستمع إليه، ثم أكد مطابقته للنص وإذن الاستخدام.';return;}
  const exact=normalize(verifiedText)===normalize(snapshot.reading.text);
  if(!exact&&!snapshot.reading.imageKey){msg.textContent='تعذر ربط النص المصحح ببصمة الصورة؛ أعد رفعها.';return;}
  if(normalize(verifiedText).length<Math.min(12,normalize(snapshot.reading.text).length)||normalize(verifiedText).length<normalize(snapshot.reading.text).length*.4){msg.textContent='يبدو النص مختصرًا جدًا. اقرأ جميع التفاصيل الحقيقية وصحّح أخطاء القراءة دون اختصار.';return;}
  const btn=$('human-add');btn.disabled=true;
  try{
   const pcm=await decode(await recording.arrayBuffer()),valid=validateSpeech(pcm,RATE,verifiedText);
   if(snapshot!==current)throw Error('تغيّرت الصورة؛ أعد اختيار التسجيل المطابق.');
   const r={id:crypto.randomUUID(),kind:'full',product:snapshot.plan.name||'',brand:snapshot.plan.brand?'فاخر من الآخر':'',transcript:verifiedText,readingKey:snapshot.reading.key,imageKey:snapshot.reading.imageKey,price:snapshot.plan.price,offer:snapshot.plan.offer,approved:true,created:Date.now(),duration:valid.duration,blob:wavBlob(valid.source,RATE)};
   await dbOp('readwrite',s=>s.put(r));
   msg.textContent='حُفظ التسجيل المعتمد. سيُستخدم تلقائيًا عند مطابقة الإعلان والنص.';await refresh();
   if(snapshot===current)await onApproved?.();
  }catch(e){msg.textContent='لم يُعتمد التسجيل: '+(e.message||String(e));}
  finally{btn.disabled=false;}
 });
 refresh();
}
