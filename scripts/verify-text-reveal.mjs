import assert from 'node:assert/strict';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {build} from '../frontend/node_modules/vite/dist/node/index.js';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const result=await build({configFile:false,logLevel:'error',build:{write:false,minify:false,lib:{entry:path.join(root,'frontend/src/services/text-reveal.ts'),formats:['es'],fileName:'text-reveal-contract'}}});
const code=(Array.isArray(result)?result[0]:result).output.find(item=>item.type==='chunk').code;
const {createTextReveal}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const original={performance:globalThis.performance,requestAnimationFrame:globalThis.requestAnimationFrame,cancelAnimationFrame:globalThis.cancelAnimationFrame};
const frames=new Map();
let identifier=0;
let clock=0;
globalThis.performance={now:()=>clock};
globalThis.requestAnimationFrame=callback=>{frames.set(++identifier,callback);return identifier;};
globalThis.cancelAnimationFrame=id=>frames.delete(id);
function tick(milliseconds=16){clock+=milliseconds;const callbacks=[...frames.values()];frames.clear();for(const callback of callbacks)callback(clock);}
const published=[];
const reveal=createTextReveal(text=>published.push(text));
try{
  reveal.push('历史回答直接呈现',false);
  assert.equal(published.at(-1),'历史回答直接呈现');
  assert.equal(frames.size,0);
  reveal.push('',false);
  const text='这是已经从服务端收到的中文正文，包含👩‍💻和e\u0301完整字符。';
  reveal.push(text,true);
  assert.equal(published.at(-1),'');
  tick();
  assert.ok(published.at(-1).length>0&&published.at(-1).length<text.length);
  const revealStarted=clock;
  for(let frame=0;frame<60&&published.at(-1)!==text;frame++)tick();
  assert.equal(published.at(-1),text);
  assert.ok(clock-revealStarted<=960,'Received short text must finish within the bounded catch-up window');
  for(const visible of published){
    if(!text.startsWith(visible))continue;
    const boundaries=[0,...Array.from(new Intl.Segmenter(undefined,{granularity:'grapheme'}).segment(text),item=>item.index+item.segment.length)];
    assert.ok(boundaries.includes(visible.length),'A frame must end on a complete grapheme');
  }
  reveal.push(text+'待显示但用户已停止的内容',true);
  const stopped=published.at(-1);
  reveal.push(text+'待显示但用户已停止的内容',true,true);
  tick(200);
  assert.equal(published.at(-1),stopped);
  assert.equal(frames.size,0);
  reveal.push('',true,true);
  assert.equal(published.at(-1),'','Invalidated content must clear even while frozen');
  reveal.push('完成后的权威全文',false);
  assert.equal(published.at(-1),'完成后的权威全文');
  reveal.push('新资料替换旧正文',true);
  assert.equal(published.at(-1),'新资料替换旧正文');
  reveal.push('',false);
  reveal.push('已收到'.repeat(2000),true);
  tick();
  assert.equal(published.at(-1),'已收到'.repeat(2000),'Large catch-up must not become a typing backlog');
  reveal.push('已收到'.repeat(2000)+'尾段',true);
  const late=[...frames.values()][0];
  const count=published.length;
  reveal.dispose();
  late?.(clock+200);
  tick();
  assert.equal(published.length,count);
  assert.equal(frames.size,0);
  console.log(JSON.stringify({receivedTextOnly:true,graphemeBoundaries:'passed',boundedReveal:'passed',freezeAndInvalidation:'passed',historyAndCompletion:'immediate',lateCallbacks:'discarded',realModelCalls:0}));
}finally{reveal.dispose();for(const [name,value]of Object.entries(original))globalThis[name]=value;}
