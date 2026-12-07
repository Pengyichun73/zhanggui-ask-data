import assert from 'node:assert/strict';
import worker, {turnstileAction} from './public-access/worker.mjs';
import {entryPath,entryCookie,hasEntryClearance} from './public-access/entry.mjs';

const keys=await crypto.subtle.generateKey({name:'RSASSA-PKCS1-v1_5',modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:'SHA-256'},true,['sign','verify']);
const jwk={...await crypto.subtle.exportKey('jwk',keys.publicKey),kid:'entry-fixture',alg:'RS256',use:'sig'};
const encode=value=>Buffer.from(JSON.stringify(value)).toString('base64url');
const now=Math.floor(Date.now()/1000);
const claims={iss:'https://entry.cloudflareaccess.com',aud:['entry'],sub:'fixture-user',email:'fixture@example.invalid',exp:now+3600};
async function jwt(value){
  const text=encode({alg:'RS256',kid:jwk.kid})+'.'+encode(value);
  const signature=await crypto.subtle.sign('RSASSA-PKCS1-v1_5',keys.privateKey,new TextEncoder().encode(text));
  return text+'.'+Buffer.from(signature).toString('base64url');
}
const assertion=await jwt(claims);
const env={PUBLIC_HOST:'entry.invalid',ACCESS_TEAM_DOMAIN:claims.iss,ACCESS_AUDIENCE:'entry',
  ORIGIN_CLIENT_ID:'fixture-id',ORIGIN_CLIENT_SECRET:'fixture-origin-value',VERCEL_ORIGIN_KEY:'fixture-origin-key',
  API_ORIGIN:'https://api.entry.invalid',VERCEL_ORIGIN:'https://frontend.entry.invalid',
  TURNSTILE_SECRET:'entry-fixture-value',TURNSTILE_SITE_KEY:'entry-public-key',TURNSTILE_HOSTNAMES:'entry.invalid',
  API_RATE_LIMITER:{async limit(){return {success:true};}},RUN_RATE_LIMITER:{async limit(){return {success:true};}}};
const request=(path,{method='GET',token,cookie,identity=assertion,origin='https://entry.invalid',html=false}={})=>new Request('https://entry.invalid'+path,{method,headers:{
  ...(identity?{'Cf-Access-Jwt-Assertion':identity}:{}),...(token?{'X-Turnstile-Token':token}:{}),...(cookie?{Cookie:cookie}:{}),
  ...(method==='POST'?{Origin:origin}:{}),...(html?{Accept:'text/html'}:{})}});
const originalFetch=globalThis.fetch;
let verifies=0;
let forwarded=0;
let result={success:true,action:'login',hostname:'entry.invalid'};
const used=new Set();
try{
  globalThis.fetch=async(url,options)=>{
    const target=new URL(url);
    if(target.pathname==='/cdn-cgi/access/certs')return Response.json({keys:[jwk]});
    if(target.hostname==='challenges.cloudflare.com'){
      verifies++;
      const token=new URLSearchParams(options.body).get('response');
      if(used.has(token))return Response.json({success:false,'error-codes':['timeout-or-duplicate']});
      used.add(token);
      return Response.json(result);
    }
    forwarded++;
    assert.ok(!options.headers.has('X-Turnstile-Token'));
    assert.ok(!(options.headers.get('cookie')??'').includes('__Host-zg_entry'));
    return Response.json({fixture:true});
  };
  assert.equal((await worker.fetch(request('/',{identity:'',html:true}),env)).status,403);
  assert.equal((await worker.fetch(request('/',{html:true}),{...env,TURNSTILE_SITE_KEY:''})).status,503);
  const gate=await worker.fetch(request('/',{html:true}),env);
  assert.equal(gate.status,200);
  assert.match(await gate.text(),/data-action="login"/);
  assert.match(gate.headers.get('Content-Security-Policy'),/frame-ancestors 'none'/);
  assert.equal(forwarded,0);
  assert.equal((await worker.fetch(request('/backend/api/v1/sessions',{method:'POST'}),env)).status,401);
  assert.equal((await worker.fetch(request(entryPath,{method:'POST',token:'cross-origin',origin:'https://elsewhere.invalid'}),env)).status,403);
  assert.equal(verifies,0);
  assert.equal((await worker.fetch(request(entryPath,{method:'POST'}),env)).status,403);
  const verified=await worker.fetch(request(entryPath,{method:'POST',token:'valid-entry'}),env);
  assert.equal(verified.status,200);
  const setCookie=verified.headers.get('Set-Cookie');
  assert.match(setCookie,/Secure; HttpOnly; SameSite=Lax/);
  assert.ok(Number(setCookie.match(/Max-Age=(\d+)/)[1])<=3600);
  const cookie=setCookie.split(';')[0];
  assert.ok(await hasEntryClearance(request('/',{cookie}),env,assertion,claims));
  assert.equal((await worker.fetch(request(entryPath,{method:'POST',token:'valid-entry'}),env)).status,403);
  const afterLogin=verifies;
  for(const path of ['/backend/api/v1/sessions','/backend/api/v1/sessions/session/runs','/backend/api/v1/sessions/session/inputs']){
    assert.equal(turnstileAction('POST',path),null);
    assert.equal((await worker.fetch(request(path,{method:'POST',cookie}),env)).status,200);
  }
  assert.equal((await worker.fetch(request('/backend/api/v1/runs/run/events',{cookie}),env)).status,200);
  assert.equal(verifies,afterLogin,'Chat and SSE must not call Siteverify again');
  assert.equal((await worker.fetch(request('/backend/api/v1/runs/run/cancel',{method:'POST'}),env)).status,200);
  assert.equal((await worker.fetch(request('/backend/api/v1/sessions',{method:'POST',cookie:cookie.slice(0,-1)+'!'}),env)).status,401);
  const different=await jwt({...claims,iat:now});
  assert.equal((await worker.fetch(request('/backend/api/v1/sessions',{method:'POST',cookie,identity:different}),env)).status,401);
  const expired=(await entryCookie(env,assertion,{exp:now-1+10})).split(';')[0].replace(/^([^=]+=)\d+/,`$1${now-1}`);
  assert.equal(await hasEntryClearance(request('/',{cookie:expired}),env,assertion,claims),false);
  assert.equal(await hasEntryClearance(request('/',{cookie}),{...env,TURNSTILE_SECRET:'rotated-fixture'},assertion,claims),false);
  for(const rejection of [{success:true,action:'task',hostname:'entry.invalid'},{success:true,action:'login',hostname:'different.invalid'},{success:false}]){
    result=rejection;
    const response=await worker.fetch(request(entryPath,{method:'POST',token:'rejected-'+verifies}),env);
    assert.equal(response.status,403);
    assert.equal(response.headers.get('Set-Cookie'),null);
  }
  assert.equal((await worker.fetch(request('/backend/api/v1/sessions',{method:'POST',cookie,identity:await jwt({...claims,exp:1})}),env)).status,403);
  const beforeLimit=forwarded;
  env.RUN_RATE_LIMITER.limit=async()=>({success:false});
  assert.equal((await worker.fetch(request('/backend/api/v1/sessions/session/runs',{method:'POST',cookie}),env)).status,429);
  assert.equal(forwarded,beforeLimit);
  console.log(JSON.stringify({loginOnlyTurnstile:'passed',signedHttpOnlyClearance:'passed',chatAndSseWithoutRechallenge:'passed',csrfReplayExpiryAndIdentityBinding:'passed',actionAndHostnameRejection:'passed',accessAndRateLimitRetained:'passed',realHumanChallenge:'not_executed'}));
}finally{globalThis.fetch=originalFetch;}
