import * as ort from './vendor/ort/ort.wasm.min.mjs';
import {loadTextToSpeech,loadVoiceStyle} from './supertonic-helper.js?v=3';
ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = new URL('./vendor/ort/',import.meta.url).href;
let modelPromise, stylePromise;
function status(message,percent){self.postMessage({type:'status',message,percent});}
self.onmessage=async({data})=>{
 try{
  if(data.action!=='synthesize')return;
  const chunks=data.chunks;
  if(!Array.isArray(chunks)||chunks.length<1||chunks.length>6||chunks.some(x=>typeof x!=='string'||x.length>180))throw Error('Invalid script');
  if(!modelPromise)modelPromise=loadTextToSpeech(new URL('./models/onnx',import.meta.url).href,{executionProviders:['wasm'],graphOptimizationLevel:'basic',enableCpuMemArena:false,enableMemPattern:false},(n,i,total)=>status('تهيئة نموذج الصوت المحلي '+i+'/'+total,42+Math.round(i/total*9))).catch(e=>{modelPromise=null;throw e;});
  const {textToSpeech}=await modelPromise;
  if(!stylePromise)stylePromise=loadVoiceStyle([new URL('./models/voice_styles/F2.json',import.meta.url).href]).catch(e=>{stylePromise=null;throw e;});
  const style=await stylePromise, parts=[];
  for(let i=0;i<chunks.length;i++){
   status('نور تُولّد التعليق '+(i+1)+'/'+chunks.length,53+Math.round(i/chunks.length*13));
   const {wav,duration}=await textToSpeech.call(chunks[i],'ar',style,7,1.04,.2,(step,total)=>status('ضبط نطق الجملة '+(i+1)+' · '+step+'/'+total,53+Math.round((i+step/total)/chunks.length*15)));
   const samples=Math.min(wav.length,Math.round(duration[0]*textToSpeech.sampleRate));
   if(!Number.isFinite(samples)||samples<textToSpeech.sampleRate*.15||samples>textToSpeech.sampleRate*30)throw Error('Invalid synthesis duration');
   const pcm=wav.slice(0,samples);
   if(!pcm.every(Number.isFinite)||!pcm.some(x=>Math.abs(x)>.001))throw Error('Silent or invalid speech');
   parts.push(pcm);
  }
  self.postMessage({type:'result',rate:textToSpeech.sampleRate,parts},parts.map(x=>x.buffer));
 }catch(e){self.postMessage({type:'error',message:String(e?.message||e).slice(0,200)});}
};
