import assert from 'node:assert/strict';
import test from 'node:test';
import {machineGateway,machineHeaders} from './mcp-gateway.mjs';

const authorization = 'Bearer zg_mcp_'+'a'.repeat(43);
function request(path='/mcp',options={}){
  return new Request('https://machine.example'+path,{method:'POST',headers:{authorization,'content-type':'application/json','cf-connecting-ip':'192.0.2.1'},body:'{}',...options});
}
const env={API_ORIGIN:'https://origin.example',ORIGIN_CLIENT_ID:'synthetic-id',ORIGIN_CLIENT_SECRET:'synthetic-secret',API_RATE_LIMITER:{limit:async()=>({success:true})}};

test('machine route rejects browser origin, unknown paths, query and methods',async()=>{
  for(const path of ['/','/backend/api/v1/mcp/call','/mcp?target=other','/mcp/'])assert.equal((await machineGateway(request(path),env)).status,404);
  assert.equal((await machineGateway(request('/mcp',{method:'GET',body:undefined}),env)).status,404);
  assert.equal((await machineGateway(request('/mcp',{headers:{authorization,origin:'https://web.example'}}),env)).status,403);
  assert.equal((await machineGateway(request('/mcp',{headers:{}}),env)).status,401);
});

test('machine request admits only protocol headers',()=>{
  const result=machineHeaders(new Headers({authorization,cookie:'private','x-zhanggui-subject':'forged','cf-access-client-secret':'forged','mcp-name':'tools/list','mcp-protocol-version':'2026-07-28'}));
  assert.equal(result.get('authorization'),authorization);
  assert.equal(result.get('mcp-name'),'tools/list');
  assert.equal(result.get('mcp-protocol-version'),'2026-07-28');
  for(const name of ['cookie','x-zhanggui-subject','cf-access-client-secret'])assert.equal(result.has(name),false);
});

test('machine forwards only fixed source with service credentials and no cookies',async()=>{
  const previous=globalThis.fetch;
  try{
    let calls=0;
    globalThis.fetch=async(url,options)=>{
      calls++;
      assert.equal(String(url),'https://origin.example/mcp');
      assert.equal(options.redirect,'manual');
      assert.equal(options.headers.get('authorization'),authorization);
      assert.equal(options.headers.get('CF-Access-Client-Secret'),env.ORIGIN_CLIENT_SECRET);
      assert.equal(options.headers.has('cookie'),false);
      return Response.json({jsonrpc:'2.0',id:1,result:{}},{headers:{'set-cookie':'not-forwarded'}});
    };
    const response=await machineGateway(request(),env);
    assert.equal(response.status,200);assert.equal(calls,1);
    assert.equal(response.headers.has('set-cookie'),false);
    assert.equal(response.headers.get('cache-control'),'private, no-store');
  }finally{globalThis.fetch=previous;}
});

test('machine fails closed on rate, body limit and HTML challenge',async()=>{
  assert.equal((await machineGateway(request(),{...env,API_RATE_LIMITER:{limit:async()=>({success:false})}})).status,429);
  assert.equal((await machineGateway(request('/mcp',{body:'x'.repeat(32769)}),env)).status,413);
  const previous=globalThis.fetch;
  try{
    globalThis.fetch=async()=>new Response('<html>challenge</html>',{status:403,headers:{'content-type':'text/html'}});
    assert.equal((await machineGateway(request(),env)).status,503);
    globalThis.fetch=async()=>{throw new Error('offline');};
    assert.equal((await machineGateway(request(),env)).status,503);
  }finally{globalThis.fetch=previous;}
});
