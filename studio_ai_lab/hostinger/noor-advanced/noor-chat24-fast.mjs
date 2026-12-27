// Browser-only Noor voice, same speaker style as Chatt24's Nabra service.
// No API calls; the selected voice is never silently replaced.
const REV='bbac0f1e6b001bfae89871be366a4b000180deb2';
const CACHE='dubaii-noor-nabra-20261227-v1';
const MODEL={name:'model.onnx',size:30542978,sha:'08c1df048f2decbff3f86dc8e625e10ff3c8d5f66dfc97881c6974272f41ca5e'};
const VOICE={name:'af_msa.bin',size:522240,sha:'129d447a7c9bdce1d5b6cb5ecb789bbfd9f427b7775131a97dfa5638583b3b92'};
const BASE=new URL('./vendor/',import.meta.url);
const delay=ms=>new Promise(r=>setTimeout(r,ms));
let assetsPromise,enginePromise,model,notify=()=>{};
const hex=buffer=>Array.from(new Uint8Array(buffer),n=>n.toString(16).padStart(2,'0')).join('');
async function valid(buffer,spec){return buffer.byteLength===spec.size&&hex(await crypto.subtle.digest('SHA-256',buffer))===spec.sha;}
async function getCache(){try{return await caches.open(CACHE);}catch{return null;}}
async function cacheRead(cache,key){try{return await cache?.match(key);}catch{return null;}}
async function cacheWrite(cache,key,bytes){try{await cache?.put(key,new Response(bytes,{headers:{'Content-Type':'application/octet-stream'}}));}catch{}}
async function range(url,a,b){let last;for(let i=0;i<3;i++){const ctrl=new AbortController();let alarm=setTimeout(()=>ctrl.abort(),45000);
 try{
  const res=await fetch(url,{headers:{Range:'bytes='+a+'-'+b},signal:ctrl.signal,cache:'no-store'});
  if(!res.ok)throw Error('HTTP '+res.status);
  const reader=res.body?.getReader();if(!reader)throw Error('Empty model response');
  let received=0;const parts=[];while(true){clearTimeout(alarm);alarm=setTimeout(()=>ctrl.abort(),45000);const {done,value}=await reader.read();if(done)break;parts.push(value);received+=value.length;if(received>MODEL.size)throw Error('Invalid model transfer');}
  const out=new Uint8Array(received);let p=0;for(const part of parts){out.set(part,p);p+=part.length;}
  if(res.status===206&&received===b-a+1&&res.headers.get('Content-Range')?.startsWith('bytes '+a+'-'+b+'/'))return {buffer:out.buffer,full:false};
  if(res.status===200)return {buffer:out.buffer,full:true};
  throw Error('Incomplete model range');
 }catch(e){last=e;if(i<2){notify('إعادة الاتصال تلقائيًا لتحميل نموذج نور…');await delay(500*(i+1));}}finally{clearTimeout(alarm);}
 }throw Error('تعذر تحميل جزء من نموذج نور: '+(last?.message||'انقطع الاتصال'));}
export async function fetchVerified(spec,update=()=>{}){
 const url=new URL(spec.name,BASE).href,key=url+'?sha='+spec.sha,cache=await getCache();
 const old=await cacheRead(cache,key);if(old){const b=await old.arrayBuffer();if(await valid(b,spec)){update(spec.size,spec.size);return b;}}
 const piece=2*1024*1024, count=Math.ceil(spec.size/piece), bytes=new Uint8Array(spec.size);
 let loaded=0,next=0,full=null;
 async function one(i){const a=i*piece,b=Math.min(spec.size,(i+1)*piece)-1,k=key+'&part='+i;
  let chunk=await cacheRead(cache,k),buffer=chunk&&await chunk.arrayBuffer();
  if(!buffer||buffer.byteLength!==b-a+1){const r=await range(url,a,b);if(r.full){if(await valid(r.buffer,spec)){full=r.buffer;loaded=spec.size;update(loaded,spec.size);return;}throw Error('ملف صوت نور غير مطابق للبصمة المعتمدة');}buffer=r.buffer;await cacheWrite(cache,k,buffer);}
  bytes.set(new Uint8Array(buffer),a);loaded+=buffer.byteLength;update(Math.min(loaded,spec.size),spec.size);
 }
 await one(next++);
 if(!full)await Promise.all(Array.from({length:Math.min(3,count-1)},async()=>{while(!full&&next<count){const i=next++;await one(i);}}));
 const result=full||bytes.buffer;
 if(!await valid(result,spec)){for(let i=0;i<count;i++)try{await cache?.delete(key+'&part='+i);}catch{}throw Error('لم تجتز ملفات نور فحص البصمة؛ أعد المحاولة لاستعادتها.');}
 await cacheWrite(cache,key,result);
 for(let i=0;i<count;i++)try{await cache?.delete(key+'&part='+i);}catch{}
 return result;
}
function assets(){return assetsPromise??=(async()=>{
 const m=fetchVerified(MODEL,(n,t)=>notify('تحميل صوت نور من الاستضافة: '+Math.round(n/t*100)+'%'));
 const v=fetchVerified(VOICE);return Promise.all([m,v]);})().catch(e=>{assetsPromise=null;throw e;});}
export function warmChat24Noor(){assets().catch(()=>{});}
function bounded(p,ms,msg){let id;return Promise.race([p,new Promise((_,rej)=>{id=setTimeout(()=>rej(Error(msg)),ms);})]).finally(()=>clearTimeout(id));}
function sentences(text){const pieces=[];for(const clause of text.match(/[^.!?؟؛،]+[.!?؟؛،]*/gu)||[text]){let buf='';for(const word of clause.trim().split(/\s+/)){if(buf&&buf.length+word.length+1>115){pieces.push(buf);buf='';}buf+=(buf?' ':'')+word;}if(buf)pieces.push(buf);}return pieces.filter(Boolean);}
export async function loadChat24Noor(onStatus=()=>{}){
 notify=onStatus;if(model)return model;if(enginePromise)return enginePromise;
 enginePromise=(async()=>{
  const [modelBytes,voiceBytes]=await assets();notify('تهيئة محرك نور نفسه بنبرة شات 24…');
  const {NabraTTS}=await import('./vendor/nabra.browser.mjs');
  const modelUrl=URL.createObjectURL(new Blob([modelBytes],{type:'application/octet-stream'})),voiceUrl=URL.createObjectURL(new Blob([voiceBytes]));
  let instance;
  try{
   const init=NabraTTS.load({device:'wasm',dtype:'fp32',numThreads:1,revision:REV,modelUrl,voiceUrl,wasmPaths:new URL('ort/',BASE).href,onProgress:({loaded,total})=>{if(total)notify('تهيئة صوت نور: '+Math.round(loaded*100/total)+'%');}});
   try{instance=await bounded(init,240000,'لم يكتمل تهيئة محرك نور على هذا الجهاز.');}catch(e){init.then(x=>x.dispose()).catch(()=>{});throw e;}
  }finally{URL.revokeObjectURL(modelUrl);URL.revokeObjectURL(voiceUrl);}
  model={rate:24000,async generate(text,index=0){
    const arr=[];let rate=0;const chunks=sentences(text);
    try{for(let i=0;i<chunks.length;i++){
     notify('نور تتحدث: الجملة '+(i+1)+' من '+chunks.length);
     const r=await bounded(instance.generate(chunks[i],{speed:[.98,1.01,.99,1.02][index%4]}),180000,'تأخر توليد جملة نور على هذا الجهاز.');
     if(!r.audio?.length||!(r.audio instanceof Float32Array)||!r.audio.every(Number.isFinite)||!r.audio.some(x=>Math.abs(x)>.002)||r.sampleRate!==24000)throw Error('لم ينتج صوت نور بصيغة سليمة.');
     rate=r.sampleRate;arr.push(r.audio);
    }}catch(e){model=null;enginePromise=null;instance.dispose().catch(()=>{});throw e;}
    const gap=Math.round(rate*.13),audio=new Float32Array(arr.reduce((n,a)=>n+a.length,0)+gap*Math.max(0,arr.length-1));let pos=0;
    for(const a of arr){audio.set(a,pos);pos+=a.length+gap;}return {audio,sampleRate:rate};
  }};return model;
 })().catch(e=>{enginePromise=null;throw e;});
 return enginePromise;
}
export async function mixNoorMusic(narr,onStatus=()=>{}){
 try{
  const ac=new OfflineAudioContext(1,narr.pcm.length,narr.rate),vb=ac.createBuffer(1,narr.pcm.length,narr.rate);vb.copyToChannel(narr.pcm,0);
  const voice=ac.createBufferSource();voice.buffer=vb;const hp=ac.createBiquadFilter();hp.type='highpass';hp.frequency.value=65;
  const warmth=ac.createBiquadFilter();warmth.type='peaking';warmth.frequency.value=250;warmth.Q.value=.8;warmth.gain.value=.9;
  const comp=ac.createDynamicsCompressor();comp.threshold.value=-18;comp.ratio.value=2.3;comp.attack.value=.01;comp.release.value=.16;
  voice.connect(hp).connect(warmth).connect(comp).connect(ac.destination);voice.start();
  const r=await fetch('/noor-auto-v2/music.mp3',{signal:AbortSignal.timeout(15000)});if(!r.ok)throw Error('music unavailable');
  const music=ac.createBufferSource();music.buffer=await ac.decodeAudioData(await r.arrayBuffer());music.loop=true;
  const gain=ac.createGain(),duration=narr.pcm.length/narr.rate;gain.gain.setValueAtTime(0,0);gain.gain.linearRampToValueAtTime(.075,Math.min(.35,duration/3));gain.gain.setValueAtTime(.075,Math.max(Math.min(.35,duration/3),duration-.4));gain.gain.linearRampToValueAtTime(0,duration);
  music.connect(gain).connect(ac.destination);music.start();
  const mixed=await ac.startRendering();return {...narr,pcm:mixed.getChannelData(0)};
 }catch(e){onStatus('تعذرت الموسيقى؛ يستمر الإنتاج بصوت نور.');return narr;}
}
