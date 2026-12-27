import {RATE,validateSpeech,buildTimeline} from './noor-human-v9.mjs?v=9';
export const REFERENCE_SHA='3417152b03472d4c075bfb7f4f3c375085d90ac3191a18c094e2ea80e4499c82';
const URL='http://127.0.0.1:8765/v1';
const KEY='noor-v11-local-pairing';
let token='';
export function setToken(value){token=String(value||'').trim();if(token.length<32)throw Error('رمز الربط المحلي غير صحيح');try{sessionStorage.setItem(KEY,token)}catch{}}
export function getToken(){if(token)return token;try{return sessionStorage.getItem(KEY)||''}catch{return ''}}
export async function health(){
 const t=getToken();if(!t)throw Error('اربط محرك نور المحلي لمرة واحدة باستخدام الرمز الخاص.');
 let r;try{r=await fetch(URL+'/health',{cache:'no-store',headers:{Authorization:'Bearer '+t},signal:AbortSignal.timeout(8000)})}
 catch{throw Error('محرك نور المحلي غير متصل، أو لم يسمح المتصفح بالاتصال المحلي. شغّل المحرك واسمح بالاتصال عند الطلب.')}
 if(!r.ok)throw Error('تعذر الربط بالمحرك المحلي؛ تحقق من الرمز.');
 const h=await r.json();
 if(h.voice_profile!=='noor-conversation-v11'||h.reference_sha256!==REFERENCE_SHA||h.language!=='ar'||h.model!=='ChatterboxMultilingualTTS')throw Error('المحرك لا يستخدم المرجع الصوتي المعتمد.');
 if(h.state!=='ready')throw Error(h.state==='error'?'فشل تحميل نموذج الصوت المحلي؛ افحص سجل المحرك.':'محرك نور يحمّل النموذج الآن. انتظر حتى يجهز.');
 if(h.busy)throw Error('محرك نور ينتج إعلانًا آخر الآن.');
 return h;
}
export function canGenerate(reading){
 return Boolean(reading?.ready&&!reading.reviewRequired&&reading.text?.trim()&&reading.text.length<=1800);
}
export async function referenceNarration(plan,reading,onStatus=()=>{}){
 if(!canGenerate(reading))throw Error('نص الإعلان يحتاج قراءة واضحة أو مراجعة، أو يتجاوز الحد الأقصى.');
 await health();
 const script=reading.text.trim(),t=getToken();
 const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(script))),x=>x.toString(16).padStart(2,'0')).join('');
 const started=Date.now();
 onStatus('نور تقرأ نص الإعلان الجديد بصوت المحادثة المرجعي…');
 const timer=setInterval(()=>onStatus('توليد صوت نور محليًا · '+Math.round((Date.now()-started)/1000)+' ثانية — لا يوجد اشتراك API. يرجى الانتظار.'),5000);
 try{
  const r=await fetch(URL+'/synthesize',{method:'POST',cache:'no-store',headers:{Authorization:'Bearer '+t,'Content-Type':'application/json'},body:JSON.stringify({reference_sha256:REFERENCE_SHA,text:script}),signal:AbortSignal.timeout(900000)});
  if(!r.ok)throw Error(r.status===409?'محرك نور ما زال مشغولًا. انتظر انتهاء الإعلان السابق.':'تعذر توليد النص من المرجع؛ لن يتم استبدال الصوت تلقائيًا.');
  if(r.headers.get('X-Noor-Reference')!==REFERENCE_SHA||r.headers.get('X-Noor-Text-Sha256')!==digest)throw Error('الملف الصوتي غير مرتبط بالنص أو المرجع الحالي.');
  if(!(r.headers.get('Content-Type')||'').startsWith('audio/wav'))throw Error('الرد ليس ملف WAV صالحًا.');
  const bytes=await r.arrayBuffer();if(bytes.byteLength<44||bytes.byteLength>RATE*60*4+44)throw Error('ملف صوت غير صالح.');
  const ac=new OfflineAudioContext(1,RATE,RATE),b=await ac.decodeAudioData(bytes);
  const pcm=new Float32Array(b.length);for(let j=0;j<b.numberOfChannels;j++){const c=b.getChannelData(j);for(let i=0;i<c.length;i++)pcm[i]+=c[i]/b.numberOfChannels;}
  if(!pcm.every(Number.isFinite)||b.duration>60)throw Error('ملف صوت غير صالح أو طويل جدًا.');
  const {source,duration}=validateSpeech(pcm,RATE,script);
  const lead=Math.round(RATE*.12),tail=Math.round(RATE*.18),out=new Float32Array(lead+source.length+tail);
  let peak=0;for(const v of source)peak=Math.max(peak,Math.abs(v));
  const gain=Math.min(1,.9/Math.max(peak,.001));for(let i=0;i<source.length;i++)out[lead+i]=source[i]*gain;
  return {pcm:out,rate:RATE,sourceDuration:duration,timeline:buildTimeline(plan,{...reading,text:script},out.length/RATE),selection:{transcript:script},mode:'reference'};
 }finally{clearInterval(timer)}
}
export function bindLocalVoice(){
 const $=id=>document.getElementById(id),field=$('noor-local-token'),message=$('noor-local-status');
 if(!field||!message)return;
 $('noor-local-check').addEventListener('click',async()=>{
  try{if(field.value.trim()){setToken(field.value);field.value=''}const h=await health();message.textContent='المحرك جاهز · '+h.device+' · المرجع المعتمد مطابق.';}catch(e){message.textContent=e.message}
 });
 if(getToken())health().then(h=>message.textContent='المحرك جاهز · '+h.device).catch(e=>message.textContent=e.message);
}
