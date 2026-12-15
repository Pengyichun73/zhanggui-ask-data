import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from '../frontend/node_modules/vite/dist/node/index.js';
import vue from '../frontend/node_modules/@vitejs/plugin-vue/dist/index.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const frontend = path.join(root, 'frontend');
const entry = path.join(frontend, 'readiness-isolated.html').replaceAll('\\', '/');
const moduleId = path.join(frontend, 'src/readiness-isolated.ts').replaceAll('\\', '/');
const source = `
import { createApp, h, ref, onBeforeUnmount } from 'vue';
import TextBlock from './components/blocks/TextBlock.vue';
import CitationBlock from './components/blocks/CitationBlock.vue';
import DecisionSummary from './components/DecisionSummary.vue';
import { savePlan, readPlan } from './features/catalog/selection-plans';
import './design-tokens.css'; import './styles.css'; import './themes.css'; import './styles/v2-workbench.css';
const summary = { route: 'knowledge', state: 'needs_review', goals: ['合成资料查证'], rules: ['未知规格保留待核对'],
  evidence_scope: '合成资料，未访问业务系统', sources: [{title:'合成资料',page_start:1,page_end:2}], evidence_count:1,
  fallback:{used:true,reasons:['合成首段超时，仅展示授权摘录']}, limitations:[], metrics:null };
createApp({ setup() {
  const text=ref(''), frozen=ref(false), selected=ref(''), restored=ref('');
  function save() {
    const id=savePlan({parent:null,purpose:'合成浏览器选型',reason:'保留待核对项',chosen:'synthetic-router',
      requirements:[],pending:['合成规格待核对'],candidates:[{skuId:'synthetic-router',model:'合成型号',quantity:2,note:'合成备注',version:1,
        facts:[{key:'model',label:'型号',summary:'合成型号',digest:'a'.repeat(64)}]}]});
    localStorage.setItem('readiness-synthetic-plan',id); restored.value=id;
  }
  function restore() { const plan=readPlan(localStorage.getItem('readiness-synthetic-plan')); restored.value=plan.purpose+' · '+plan.pending.join('、'); }
  let timer; let offset=0;
  const full='真实渲染组件的合成正文，用于核对渐显和冻结行为。'.repeat(12);
  function stop() { frozen.value=true; clearInterval(timer); }
  function start() { clearInterval(timer); text.value=''; frozen.value=false; offset=0;
    timer=setInterval(()=>{ offset+=8; text.value=full.slice(0,offset); if(offset>=full.length)clearInterval(timer); },80); }
  onBeforeUnmount(()=>clearInterval(timer));
  return ()=>h('main',{class:'page-view',style:{maxWidth:'960px',padding:'24px',margin:'auto'}},[
    h('h1','隔离合成界面验收'), h('p','只渲染现有组件，不连接后端、不访问文件原件。'),
    h('div',{class:'button-row'},[
      h('button',{id:'start',onClick:start},'开始合成分片'), h('button',{id:'stop',onClick:stop},'冻结显示'),
      h('button',{id:'late',onClick:()=>{text.value+='迟到内容';}},'追加迟到分片'),
      h('button',{id:'reset',onClick:()=>{stop();text.value='';}},'清空失效内容')]),
    h('section',{class:'section-card'},[h(TextBlock,{block:{type:'text',text:text.value,deliveryState:'streaming'},streaming:true,displayFrozen:frozen.value}),
      h('div',{class:'citation-strip',role:'group','aria-label':'合成来源'},Array.from({length:4},(_,index)=>h(CitationBlock,{
        block:{type:'citation',citation:{id:'source-'+index,title:'合成资料 '+index,section:'章节',text:'合成摘录',pageStart:1,pageEnd:2}},
        index:index+1,selectedCitationId:selected.value,onCitation:value=>{selected.value=value.id;}}))),
    h('p',{id:'selection'},selected.value)]), h(DecisionSummary,{summary}),
    h('button',{id:'save-plan',onClick:save},'保存合成方案'), h('button',{id:'restore-plan',onClick:restore},'读取合成方案'),
    h('p',{id:'restored-plan'},restored.value)]);
}}).mount('#app');`;
await build({ root: frontend, configFile: false, logLevel: 'warn', plugins: [vue(), {
  name: 'readiness-isolated-browser', enforce: 'pre',
  resolveId(id) {
    const normalized = id.replaceAll('\\', '/');
    if (normalized === '/src/readiness-isolated.ts') return moduleId;
    if (normalized === entry || normalized === moduleId) return normalized;
  },
  load(id) {
    if (id === entry) return '<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><div id="app"></div><script type="module" src="/src/readiness-isolated.ts"></script></html>';
    if (id === moduleId) return source;
  },
}], build: { outDir: path.join(root, '.deploy/readiness-browser/dist'), emptyOutDir: false, rollupOptions: { input: entry } } });
console.log(JSON.stringify({ output: '.deploy/readiness-browser/dist', syntheticOnly: true }));
