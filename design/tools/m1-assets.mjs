import fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {call,saveJson} from '../../scripts/public-access/managed-hub.mjs';

const root='design/m1-workspace';
const screens={};
for(const variant of ['desktop','compact','tablet','mobile']){
 const response=JSON.parse(await fs.readFile(`.deploy/m1-layout-20261208/${variant}-response.json`,'utf8'));
 const screen=response.outputComponents.flatMap(component=>component.design?.screens??[])[0];
 if(!screen)throw Error('Generation response has no screen');
 const result={screenId:screen.id,name:screen.name,title:screen.title,rasterDimensions:[Number(screen.width),Number(screen.height)]};
 for(const [field,extension] of [['htmlCode','html'],['screenshot','png']]){
  const resource=screen[field]?.name;
  if(!resource)throw Error('Missing generated asset');
  const asset=await call('google-stitch__download_file',{name:resource});
  const bytes=field==='htmlCode'?Buffer.from(asset.html,'utf8'):Buffer.from(asset.image,'base64');
  await fs.writeFile(`${root}/${variant}.${extension}`,bytes);
  result[extension]={file:`${variant}.${extension}`,sha256:createHash('sha256').update(bytes).digest('hex')};
 }
 screens[variant]=result;
 console.log(JSON.stringify({variant,screenId:screen.id,assetsArchived:true}));
}
await saveJson(root+'/manifest.json',{phase:'M1',updatedOn:'2026-12-08',sourceCommit:'c80e7d155524b757b79937db6938f340065591d2',status:'stitch_archived_figma_pending',stitch:{projectId:'820785472956709728',designSystem:'assets/17658321430592225279',readOnlyVerifiedBeforeGeneration:true,screens},geometry:{header:64,panelWide:400,panelCompact:360,panelMin:360,panelMax:420,mainMin:512,rail:48,dockedBreakpoint:1100,sheetBreakpoint:480,cardMin:224,gap:16},figma:{sourcePageId:'37:24',fileKey:JSON.parse(await fs.readFile('design/round2-layout/manifest.json','utf8')).figma.fileKey},verification:{testsRun:false,servicesStarted:false,deploymentPerformed:false}});
