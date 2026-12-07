import assert from 'node:assert/strict';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {build} from '../frontend/node_modules/vite/dist/node/index.js';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const built=await build({configFile:false,logLevel:'error',define:{'import.meta.env.VITE_PERFORMANCE_LOGS':'"false"'},
  plugins:[{name:'submission-entry',enforce:'pre',
    resolveId(source){
      if(source==='./turnstile')return '\0submission-turnstile';
      if(source.replaceAll('\\','/').endsWith('/submission-entry.ts'))return '\0submission-entry';
    },
    load(identifier){
      if(identifier==='\0submission-turnstile')return `export async function getTurnstileToken(action){if(globalThis.rejectedAction===action)throw new Error('验证已取消');return 'synthetic';}`;
      if(identifier==='\0submission-entry')return `export * from ${JSON.stringify(path.join(root,'frontend/src/platform.ts').replaceAll('\\','/'))};export * from ${JSON.stringify(path.join(root,'frontend/src/services/api.ts').replaceAll('\\','/'))};`;
    }}],
  build:{write:false,minify:false,lib:{entry:path.join(root,'submission-entry.ts'),formats:['es'],fileName:'submission-contract'}}});
const code=(Array.isArray(built)?built[0]:built).output.find(item=>item.type==='chunk').code;
const stored=new Map();
const timers=new Set();
const original={window:globalThis.window,localStorage:globalThis.localStorage,fetch:globalThis.fetch,rejectedAction:globalThis.rejectedAction};
globalThis.localStorage={getItem:key=>stored.get(key)??null,setItem:(key,value)=>stored.set(key,value),removeItem:key=>stored.delete(key)};
globalThis.window={location:{hash:''},setTimeout(callback,delay){const timer=setTimeout(callback,delay);timers.add(timer);return timer;},clearTimeout(timer){clearTimeout(timer);timers.delete(timer);}};
try{
  const {PlatformApi,PlatformApiError,RequestNotSentError,state,sessionRecovery,createSession,send}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
  const api=new PlatformApi('http://isolated.invalid');
  let requests=[];
  globalThis.fetch=async(url,init)=>{requests.push({url,init});throw new TypeError('lost response');};
  globalThis.rejectedAction='session';
  await assert.rejects(api.createSession('knowledge'),error=>error instanceof RequestNotSentError);
  assert.equal(requests.length,0);
  globalThis.rejectedAction=null;
  await assert.rejects(api.createSession('knowledge'),error=>error instanceof TypeError&&!(error instanceof RequestNotSentError));
  assert.equal(requests.length,1);
  globalThis.fetch=async()=>Response.json({error:{code:'PUBLIC_GATEWAY_REJECTED',message:'Human verification required'}},{status:403});
  await assert.rejects(api.createSession('knowledge'),error=>error instanceof RequestNotSentError&&error.status===403);
  globalThis.fetch=async()=>Response.json({error:{code:'CUSTOMER_SCOPE_REQUIRED',message:'not allowed'}},{status:403});
  await assert.rejects(api.createRun('session',{query:'query',mode:'auto',artifact_ids:[],idempotency_key:'key'}),error=>error instanceof PlatformApiError&&!(error instanceof RequestNotSentError));
  for(const mode of ['knowledge','analytics','auto']){
    createSession();
    const localId=state.sessionId;
    const query='isolated '+mode+' question';
    globalThis.rejectedAction='session';
    requests=[];
    globalThis.fetch=async(url)=>{requests.push(url);throw Error('must not fetch');};
    await send(query,mode);
    assert.equal(requests.length,0);
    assert.equal(state.runs[0].status,'failed');
    assert.equal(sessionRecovery[localId].status,'ready');
    assert.equal(state.sessions.find(item=>item.id===localId).draft,query);
    globalThis.rejectedAction='task';
    globalThis.fetch=async(url)=>{
      requests.push(url);
      if(url.endsWith('/sessions'))return Response.json({session_id:'server-'+mode,version:1});
      if(url.endsWith('/service-cases'))return Response.json({case_id:'case-'+mode,session_id:'server-'+mode,version:1,status:'open',answer_run_id:null,demo:true});
      throw Error('task must not fetch');
    };
    await send(query,mode);
    assert.equal(state.runs[0].status,'failed');
    assert.equal(sessionRecovery[localId].status,'ready');
    assert.ok(!requests.some(url=>url.endsWith('/runs')));
    if(mode==='knowledge'){
      const pending={id:'pending-choice',version:1,question:'补充问题',source:'knowledge',backend:true};
      state.inputs[localId]=pending;
      globalThis.rejectedAction='action';
      await send('补充内容',mode);
      assert.equal(state.runs[0].status,'failed');
      assert.deepEqual({...state.inputs[localId]},pending,'Verification failure must preserve the existing pending interaction');
      assert.equal(sessionRecovery[localId].status,'ready');
      delete state.inputs[localId];
    }
    globalThis.rejectedAction=null;
    globalThis.fetch=async(url)=>{
      requests.push(url);
      if(url.endsWith('/runs'))throw new TypeError('synthetic lost task response');
      if(url.endsWith('/case-auto'))return Response.json({case_id:'case-auto',session_id:'server-auto',version:1,status:'open',answer_run_id:null,demo:true});
      throw Error('unexpected request');
    };
    await send(query,mode);
    assert.equal(state.runs[0].status,'interrupted');
    assert.equal(sessionRecovery[localId].status,'error');
    const count=requests.length;
    await send(query,mode);
    assert.equal(requests.length,count,'Unknown submissions remain locked and are never automatically replayed');
  }
  console.log(JSON.stringify({beforeFetchFailure:'safe_manual_retry',gatewayVerificationFailure:'safe_manual_retry',pendingInput:'preserved',businessForbidden:'unchanged',lostTaskResponse:'requires_recovery',modes:3,realModelCalls:0}));
}finally{
  for(const timer of timers)clearTimeout(timer);
  for(const [key,value] of Object.entries(original))globalThis[key]=value;
}
