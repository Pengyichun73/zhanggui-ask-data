import fs from 'node:fs/promises';
import {call,saveJson} from '../../scripts/public-access/managed-hub.mjs';
const variant=process.argv[2];
if(!['list','detail'].includes(variant))throw Error('Unknown variant');
const path=`design/m2-catalog/${variant}-intent.json`;
try{await fs.access(path);throw Error('Existing intent must be reconciled')}catch(error){if(error.code!=='ENOENT')throw error;}
const request={projectId:'820785472956709728',designSystem:'assets/17658321430592225279',deviceType:'DESKTOP',prompt:`Create a Chinese editable-design proposal titled M2 Catalog ${variant}. ${variant==='list'?'Focus on 1440x900 catalog list with category, keyword, typed spec filters, explicit submit and pagination.':'Focus on 1280x800 product detail with source-backed specifications, missing image placeholder and document metadata. Also annotate 390px stacking.'}\n${await fs.readFile('design/m2-catalog/brief.md','utf8')}`};
await saveJson(path,{requestedAt:new Date().toISOString(),request});
const result=await call('google-stitch__generate_screen_from_text',request);
await saveJson(`.deploy/m2-catalog-20261208/${variant}-response.json`,result);
const screen=result.outputComponents.flatMap(item=>item.design?.screens??[])[0];
if(!screen)throw Error('No screen in response');
for(const [field,extension]of [['htmlCode','html'],['screenshot','png']]){
 const asset=await call('google-stitch__download_file',{name:screen[field].name});
 await fs.writeFile(`design/m2-catalog/${variant}.${extension}`,field==='htmlCode'?asset.html:Buffer.from(asset.image,'base64'));
}
await saveJson(`design/m2-catalog/${variant}-screen.json`,{id:screen.id,name:screen.name,rasterDimensions:[Number(screen.width),Number(screen.height)]});
console.log(JSON.stringify({variant,screenId:screen.id,archived:true}));
