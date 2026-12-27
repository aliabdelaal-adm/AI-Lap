import assert from 'node:assert/strict';
import {health, setToken, REFERENCE_SHA, canGenerate} from '../release/noor-reference-local.mjs';
setToken('test-only-local-token-'+'x'.repeat(36));
const approved='3417152b03472d4c075bfb7f4f3c375085d90ac3191a18c094e2ea80e4499c82';
const prior='79df5dd8f55a403e758e33b13ed1dd44acae43661959c19c46e1b4d33a84371e';
assert.equal(REFERENCE_SHA,approved);
const report={state:'ready',voice_profile:'noor-conversation-v11',reference_sha256:approved,language:'ar',model:'ChatterboxMultilingualTTS',device:'test',busy:false};
globalThis.fetch=async()=>({ok:true,json:async()=>report});
assert.equal((await health()).reference_sha256,approved);
for(const invalid of [{reference_sha256:prior},{voice_profile:'legacy'},{model:'other'},{language:'en'}]){
 globalThis.fetch=async()=>({ok:true,json:async()=>({...report,...invalid})});
 await assert.rejects(health,/المرجع الصوتي المعتمد/);
}
globalThis.fetch=async()=>({ok:true,json:async()=>({...report,state:'starting'})});
await assert.rejects(health,/يحمّل النموذج/);
assert(canGenerate({ready:true,reviewRequired:false,text:'مالح فاخر من الآخر، ٩٠ درهم.'}));
assert(!canGenerate({ready:true,reviewRequired:true,text:'سعر غير واضح'}));
console.log('PASS: exact conversation voice profile, reference SHA, language/model, no legacy/alternate reference, low OCR confidence rejection.');
