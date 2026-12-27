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
// Keep the full thought and punctuation together rather than restarting the model at every comma.
// A long scene is split only at word boundaries as a safety measure.
export function spokenThoughts(text) {
 const clean=String(text).trim().replace(/(?:\.{2,}|…+)/g,'، ').replace(/\s+([،؛؟!])/g,'$1').replace(/([،؛])(?:\s*[،؛])+/g,'$1').replace(/([!؟])\s*([،؛])/g,'$1').replace(/\s+/g,' ');
 const count=t=>t.replace(/\p{M}/gu,'').length;
 if(count(clean)<=125)return clean?[clean]:[];
 const parts=[];let buf='';
 for(const word of clean.split(/\s+/)){if(buf&&count(buf+' '+word)>125){parts.push(buf);buf='';}buf+=(buf?' ':'')+word;}
 if(buf)parts.push(buf);return parts;
}
// Remove only unusually long, nearly-silent pauses; never remove voiced consonants or add breaths.
export function tightenQuiet(pcm,rate){
 const n=Math.round(rate*.0125),min=Math.round(rate*.46),keep=Math.round(rate*.23),keepEdge=Math.round(rate*.085);
 let peak=0;for(const x of pcm)peak=Math.max(peak,Math.abs(x));
 const gate=Math.max(.0018, Math.min(.0045,peak*.009));const out=[];let cursor=0,begin=-1;
 for(let i=0;i<=pcm.length;i+=n){let end=Math.min(pcm.length,i+n),e=0;for(let j=i;j<end;j++)e+=pcm[j]*pcm[j];
  const quiet=end>i&&Math.sqrt(e/(end-i))<gate;
  if(quiet&&begin<0)begin=i;
  if((!quiet||end===pcm.length)&&begin>=0){const stop=quiet?end:i,len=stop-begin;
   if(len>min){const trim=begin===0||stop===pcm.length?keepEdge:keep;const before=begin===0?0:Math.ceil(trim/2),after=stop===pcm.length?0:Math.floor(trim/2);out.push(pcm.subarray(cursor,begin+before));cursor=stop-after;}
   begin=-1;
  }
 }
 out.push(pcm.subarray(cursor));const result=new Float32Array(out.reduce((n,a)=>n+a.length,0));let pos=0;for(const a of out){result.set(a,pos);pos+=a.length;}return result;
}
// Conservative pitch correction: lower the excessive high register without changing phrase length.
// WSOLA aligns waveform periods during overlap, avoiding the robotic stutter of naive frame cutting.
export function lowerRegister(pcm,rate,semitones=2.3){
 if(pcm.length<rate*.28||!Number.isFinite(semitones)||semitones<=0)return pcm;
 const ratio=2**(-Math.min(2.6,semitones)/12),len=Math.ceil(pcm.length/ratio),slow=new Float32Array(len);
 for(let i=0;i<len;i++){const p=i*ratio,j=Math.floor(p),f=p-j;slow[i]=(pcm[Math.min(j,pcm.length-1)]||0)*(1-f)+(pcm[Math.min(j+1,pcm.length-1)]||0)*f;}
 const win=Math.round(rate*.036),hop=Math.round(rate*.018),overlap=win-hop,search=Math.round(rate*.010),out=new Float32Array(pcm.length+win);
 out.set(slow.subarray(0,win));let last=0;
 function corr(at,pos,stride){let xy=0,xx=1e-9,yy=1e-9;for(let j=0;j<overlap;j+=stride){const x=out[pos+j],y=slow[at+j]||0;xy+=x*y;xx+=x*x;yy+=y*y;}return xy/Math.sqrt(xx*yy);}
 for(let pos=hop;pos<pcm.length;pos+=hop){
  const expected=Math.round(pos/ratio),maxStart=Math.max(0,slow.length-win),lo=Math.max(last+1,expected-search,0),hi=Math.min(maxStart,expected+search);
  let best=Math.min(maxStart,expected),score=-Infinity;
  for(let at=lo;at<=hi;at+=4){const c=corr(at,pos,4)-.08*Math.abs(at-expected)/search;if(c>score){score=c;best=at;}}
  const coarse=best;for(let at=Math.max(lo,coarse-4);at<=Math.min(hi,coarse+4);at++){const c=corr(at,pos,2)-.08*Math.abs(at-expected)/search;if(c>score){score=c;best=at;}}
  for(let j=0;j<win;j++){const x=slow[best+j]||0;if(j<overlap){const w=.5-.5*Math.cos(Math.PI*j/overlap);out[pos+j]=out[pos+j]*(1-w)+x*w;}else out[pos+j]=x;}
  last=best;
 }
 const result=out.slice(0,pcm.length),fade=Math.min(Math.round(rate*.009),result.length>>1);
 for(let i=0;i<fade;i++){result[i]*=i/fade;result[result.length-1-i]*=i/fade;}return result;
}
async function warmVoice(pcm,rate){
 const voiced=lowerRegister(tightenQuiet(pcm,rate),rate,2.3);
 // Warmth and controlled sibilance on the voice itself; music is mixed later.
 try{
  const ac=new OfflineAudioContext(1,voiced.length,rate),vb=ac.createBuffer(1,voiced.length,rate);vb.copyToChannel(voiced,0);
  const src=ac.createBufferSource();src.buffer=vb;
  const hp=ac.createBiquadFilter();hp.type='highpass';hp.frequency.value=62;
  const low=ac.createBiquadFilter();low.type='lowshelf';low.frequency.value=240;low.gain.value=1.7;
  const harsh=ac.createBiquadFilter();harsh.type='peaking';harsh.frequency.value=2900;harsh.Q.value=.8;harsh.gain.value=-1.5;
  const air=ac.createBiquadFilter();air.type='highshelf';air.frequency.value=5500;air.gain.value=-.75;
  const comp=ac.createDynamicsCompressor();comp.threshold.value=-18;comp.knee.value=20;comp.ratio.value=1.6;comp.attack.value=.018;comp.release.value=.16;
  src.connect(hp).connect(low).connect(harsh).connect(air).connect(comp).connect(ac.destination);src.start();
  const rendered=(await ac.startRendering()).getChannelData(0);
  if(rendered.length===voiced.length&&rendered.every(Number.isFinite)&&rendered.some(x=>Math.abs(x)>.002))return rendered;
 }catch{}
 return voiced;
}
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
    const arr=[];let rate=0;const chunks=spokenThoughts(text);if(!chunks.length)throw Error('لا يوجد نص صالح للنطق.');
    try{for(let i=0;i<chunks.length;i++){
     notify('نور تُلقي المشهد بنبرة دافئة ومتّصلة…');
     const r=await bounded(instance.generate(chunks[i],{speed:[.97,1.025,.96,1.015][index%4]}),180000,'تأخر توليد جملة نور على هذا الجهاز.');
     if(!r.audio?.length||!(r.audio instanceof Float32Array)||!r.audio.every(Number.isFinite)||!r.audio.some(x=>Math.abs(x)>.002)||r.sampleRate!==24000)throw Error('لم ينتج صوت نور بصيغة سليمة.');
     rate=r.sampleRate;arr.push(await warmVoice(r.audio,rate));
    }}catch(e){model=null;enginePromise=null;instance.dispose().catch(()=>{});throw e;}
    const gap=Math.round(rate*.17),audio=new Float32Array(arr.reduce((n,a)=>n+a.length,0)+gap*Math.max(0,arr.length-1));let pos=0;
    for(const a of arr){audio.set(a,pos);pos+=a.length+gap;}return {audio,sampleRate:rate};
  }};return model;
 })().catch(e=>{enginePromise=null;throw e;});
 return enginePromise;
}
export async function mixNoorMusic(narr,onStatus=()=>{}){
 try{
  const ac=new OfflineAudioContext(1,narr.pcm.length,narr.rate),vb=ac.createBuffer(1,narr.pcm.length,narr.rate);vb.copyToChannel(narr.pcm,0);
  const voice=ac.createBufferSource();voice.buffer=vb;voice.connect(ac.destination);voice.start();
  const r=await fetch('/noor-auto-v2/music.mp3',{signal:AbortSignal.timeout(15000)});if(!r.ok)throw Error('music unavailable');
  const music=ac.createBufferSource();music.buffer=await ac.decodeAudioData(await r.arrayBuffer());music.loop=true;
  const gain=ac.createGain(),duration=narr.pcm.length/narr.rate;gain.gain.setValueAtTime(0,0);gain.gain.linearRampToValueAtTime(.06,Math.min(.35,duration/3));gain.gain.setValueAtTime(.06,Math.max(Math.min(.35,duration/3),duration-.4));gain.gain.linearRampToValueAtTime(0,duration);
  music.connect(gain).connect(ac.destination);music.start();
  const mixed=await ac.startRendering();return {...narr,pcm:mixed.getChannelData(0)};
 }catch(e){onStatus('تعذرت الموسيقى؛ يستمر الإنتاج بصوت نور.');return narr;}
}


// Optional audition: the same exact engine used by automatic production, not a fixed recording.
export const HABOOL_PREVIEW='هَلَّا وَالله، شُوفُوا وِيَّاي هَالحُبُول مِنْ فَاخِر مِنِ الآخِر. خَاطِرْكُم بِشِيّ يِحَلِّي اللَّمَّة؟ دِشُّوا وَشُوفُوا التَّفَاصِيل.';
function wav(pcm,rate){
 const b=new ArrayBuffer(44+pcm.length*2),v=new DataView(b);
 for(const [i,t] of [[0,'RIFF'],[8,'WAVE'],[12,'fmt '],[36,'data']])for(let k=0;k<t.length;k++)v.setUint8(i+k,t.charCodeAt(k));
 v.setUint32(4,b.byteLength-8,true);v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);v.setUint32(40,pcm.length*2,true);
 let peak=.001;for(const p of pcm)peak=Math.max(peak,Math.abs(p));const gain=Math.min(2,.89/peak);
 for(let i=0;i<pcm.length;i++){const x=Math.max(-1,Math.min(1,pcm[i]*gain));v.setInt16(44+2*i,Math.round(x*32767),true);}
 return new Blob([b],{type:'audio/wav'});
}
export function bindNoorAudition(){
 const btn=document.getElementById('noor-audition'),msg=document.getElementById('noor-audition-status'),player=document.getElementById('noor-audition-player'),link=document.getElementById('noor-audition-download'),photo=document.getElementById('photo'),start=document.getElementById('start'),demo=document.getElementById('demo');
 if(!btn||!msg||!player||!link||!photo||!start||!demo)return;
 let url;
 btn.addEventListener('click',async()=>{
  if(photo.disabled){msg.textContent='انتظر انتهاء الإنتاج الحالي أولًا.';return;}
  const state=[start.disabled,demo.disabled,photo.disabled];btn.disabled=start.disabled=demo.disabled=photo.disabled=true;
  try{msg.textContent='تجهيز معاينة نور…';const engine=await loadChat24Noor(x=>{msg.textContent=x;});const r=await engine.generate(HABOOL_PREVIEW,0);
   if(url)URL.revokeObjectURL(url);url=URL.createObjectURL(wav(r.audio,r.sampleRate));player.src=url;player.hidden=false;link.href=url;link.hidden=false;msg.textContent='معاينة إعلان الحبول — من نفس محرك الإنتاج. اضغط تشغيل للاستماع.';
  }catch(e){msg.textContent='تعذرت المعاينة: '+(e?.message||'خطأ في الصوت');}
  finally{btn.disabled=false;[start.disabled,demo.disabled,photo.disabled]=state;}
 });
}
