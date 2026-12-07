import assert from 'node:assert/strict';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {resolveConfig} from '../frontend/node_modules/vite/dist/node/index.js';

const frontend=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../frontend');
const previousDirectory=process.cwd();
const previous={VERCEL_ENV:process.env.VERCEL_ENV,VITE_TURNSTILE_SITE_KEY:process.env.VITE_TURNSTILE_SITE_KEY};
try{
  process.chdir(frontend);
  process.env.VERCEL_ENV='production';
  process.env.VITE_TURNSTILE_SITE_KEY='';
  await assert.rejects(resolveConfig({configFile:path.join(frontend,'vite.config.ts'),logLevel:'silent',mode:'test'},'build'),/requires VITE_TURNSTILE_SITE_KEY/);
  process.env.VITE_TURNSTILE_SITE_KEY='synthetic-public-site-key';
  const production=await resolveConfig({configFile:path.join(frontend,'vite.config.ts'),logLevel:'silent',mode:'test'},'build');
  assert.equal(production.env.VITE_TURNSTILE_SITE_KEY,'synthetic-public-site-key');
  delete process.env.VERCEL_ENV;
  process.env.VITE_TURNSTILE_SITE_KEY='';
  await resolveConfig({configFile:path.join(frontend,'vite.config.ts'),logLevel:'silent',mode:'test'},'build');
  console.log(JSON.stringify({productionWithoutSiteKey:'build_rejected',productionWithSiteKey:'configured',localWithoutSiteKey:'unchanged',realChallenges:0}));
}finally{
  process.chdir(previousDirectory);
  for(const [name,value] of Object.entries(previous)){
    if(value===undefined)delete process.env[name];else process.env[name]=value;
  }
}
