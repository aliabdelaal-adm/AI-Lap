"use strict";
(() => {
 const q=id=>document.getElementById(id), input=q("image"), go=q("make"), status=q("status"), conn=q("connection");
 const csrf=document.querySelector('meta[name="csrf-token"]').content;
 let online=false, active=false, pictureURL=null, videoURL=null;
 const call=async(action,opts={})=>{
   const r=await fetch("?action="+action,{...opts,cache:"no-store",credentials:"same-origin"});
   const j=await r.json();if(!r.ok)throw Error(j.error||j.message||"تعذر الاتصال");return j;
 };
 const sync=()=>{go.disabled=!online||!input.files.length||active};
 async function ping(){try{const r=await call("status");online=r.online;conn.textContent=online?"جهاز المعالجة متصل":"جهاز المعالجة غير متصل";conn.classList.toggle("online",online)}catch{online=false;conn.textContent="تعذر فحص المحرك"}sync()}
 input.addEventListener("change",()=>{const f=input.files[0];if(pictureURL)URL.revokeObjectURL(pictureURL);q("thumb").hidden=!f;q("uploadText").hidden=!!f;if(f){pictureURL=URL.createObjectURL(f);q("thumb").src=pictureURL}sync()});
 go.addEventListener("click",async()=>{
   const f=input.files[0];if(!f||active||!online)return;
   active=true;sync();status.textContent="جارٍ إرسال الصورة إلى قائمة الإنتاج الخاصة بك…";q("report").textContent="";
   q("download").hidden=true;q("video").hidden=true;q("empty").hidden=false;if(videoURL)URL.revokeObjectURL(videoURL);
   try{
     const body=new FormData();body.append("image",f);
     const job=await call("create",{method:"POST",headers:{"X-CSRF-Token":csrf},body});
     for(let n=0;n<480;n++){
       await new Promise(r=>setTimeout(r,3000));
       const j=await call("job&id="+encodeURIComponent(job.id));
       status.textContent=j.status==="running"?"نور تحلل الصورة وتُولّد الصوت والفيديو محليًا…":"بانتظار جهاز المعالجة…";
       if(j.script||j.transcript)q("report").textContent="النص: "+(j.script||"")+"\nالفحص الصوتي: "+(j.transcript||"");
       if(j.status==="failed")throw Error(j.error||"لم يكتمل الإنتاج");
       if(j.status==="ready"){
          const r=await fetch(j.download,{credentials:"same-origin",cache:"no-store"});if(!r.ok)throw Error("تعذر تنزيل المعاينة");
          videoURL=URL.createObjectURL(await r.blob());q("video").src=videoURL;q("video").hidden=false;q("empty").hidden=true;
          q("download").href=videoURL;q("download").download="noor-cinematic-preview.mp4";q("download").hidden=false;
          status.textContent="اكتملت المعاينة واجتازت الفحص الآلي. استمع إلى النطق قبل النشر.";return;
       }
     }throw Error("انتهت مهلة انتظار المهمة؛ لا تُرسل طلباً آخر قبل التحقق.");
   }catch(e){status.textContent=e.message}finally{active=false;await ping()}
 });
 ping();setInterval(ping,15000);
})();
