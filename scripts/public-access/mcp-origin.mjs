import http from 'node:http';
import {Transform} from 'node:stream';
import {machineBodyLimit,machineHeaders} from './mcp-gateway.mjs';

export function forwardMachine(request,response,port=8011) {
  const reject = status => response.writeHead(status,{'Cache-Control':'no-store'}).end();
  if (request.method !== 'POST' || request.headers.upgrade || Object.hasOwn(request.headers,'origin')) { reject(403); return; }
  if (!/^Bearer zg_mcp_[A-Za-z0-9_-]{43}$/i.test(request.headers.authorization ?? '')) { reject(401); return; }
  const length=request.headers['content-length'];
  if(length && (!/^\d+$/.test(length) || Number(length)>machineBodyLimit)){reject(413);return;}
  const incoming=new Headers(Object.entries(request.headers).flatMap(([name,value])=>value===undefined?[]:[[name,Array.isArray(value)?value.join(', '):value]]));
  const upstream=http.request({hostname:'127.0.0.1',port,path:'/mcp',method:'POST',headers:Object.fromEntries(machineHeaders(incoming))},result=>{
    const headers={'cache-control':'private, no-store','x-content-type-options':'nosniff'};
    for(const name of ['content-type','mcp-protocol-version','retry-after'])if(result.headers[name])headers[name]=result.headers[name];
    result.on('error',()=>response.destroy());
    response.writeHead(result.statusCode??503,headers);
    result.pipe(response);
  });
  const timer=setTimeout(()=>upstream.destroy(),35000);
  upstream.on('error',()=>{if(!response.headersSent)reject(503);else response.destroy();});
  request.on('aborted',()=>upstream.destroy());
  request.on('error',()=>upstream.destroy());
  response.on('close',()=>{clearTimeout(timer);if(!response.writableFinished)upstream.destroy();});
  let size=0;
  const limiter=new Transform({transform(chunk,encoding,callback){size+=chunk.length;if(size>machineBodyLimit){if(!response.headersSent)reject(413);callback(new Error('Input limit'));}else callback(null,chunk);}});
  limiter.on('error',()=>upstream.destroy());
  request.pipe(limiter).pipe(upstream);
}
