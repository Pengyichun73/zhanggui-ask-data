import fs from 'node:fs/promises';
import {call,saveJson} from '../../scripts/public-access/managed-hub.mjs';

const root='design/m1-workspace';
const args=process.argv.slice(2);
const variants={
 desktop:{deviceType:'DESKTOP',label:'M1 V2 · 1440 停靠与折叠',geometry:'1440×900 logical viewport. Four product-layout cards per row, 400px docked right companion panel, 64px header. Explain 48px collapsed rail in a small annotation.'},
 compact:{deviceType:'DESKTOP',label:'M1 V2 · 1280 紧凑停靠',geometry:'1280×800 logical viewport. Three product-layout cards per row, 360px docked right companion panel, 64px header; 360–420px separator drag range and long name wrapping.'},
 tablet:{deviceType:'TABLET',label:'M1 V2 · 760 右侧覆层',geometry:'760×900 logical viewport. Full-width canvas with 18px side padding. Show 420px right overlay below 64px header, neutral 20% scrim; panel has close/back control.'},
 mobile:{deviceType:'MOBILE',label:'M1 V2 · 390 底部面板',geometry:'390×844 logical viewport. One-column layout, 16px side padding. Show a bottom sheet occupying available space below header with visible close control and bottom safe area. No desktop sidebar.'},
};
const brief=await fs.readFile(root+'/brief.md','utf8');
for(const key of args){
 const variant=variants[key];
 if(!variant)throw Error('Unknown design variant');
 const request={projectId:'820785472956709728',designSystem:'assets/17658321430592225279',deviceType:variant.deviceType,prompt:`Create a restrained Chinese B2B device-selection workspace proposal titled ${variant.label}. ${variant.geometry}\n${brief}\nUse only neutral surfaces and blue interactive accents. Do not add prices, technical specifications, payment, inventory, login, fictional AI answers, customer data or backend identifiers. Keep a clearly marked link 原工作台. Emphasize actual independent scrolling and companion-panel space. This is M1 layout only. Render Chinese labels legibly.`};
 const intentPath=`${root}/${key}-intent.json`;
 try{await fs.access(intentPath);throw Error('Existing intent must be reconciled; generation not resubmitted')}catch(error){if(error.code!=='ENOENT')throw error;}
 await saveJson(intentPath,{requestedAt:new Date().toISOString(),label:variant.label,request});
 const response=await call('google-stitch__generate_screen_from_text',request);
 await saveJson(`.deploy/m1-layout-20261208/${key}-response.json`,response);
 console.log(JSON.stringify({variant:key,responseArchived:true,keys:Object.keys(response)}));
}
