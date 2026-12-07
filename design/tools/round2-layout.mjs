import fs from 'node:fs/promises';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { call, saveJson } from '../../scripts/public-access/managed-hub.mjs';

const directory = path.resolve('design/round2-layout');
const statePath = path.join(directory, 'manifest.json');
const read = async file => JSON.parse((await fs.readFile(file, 'utf8')).replace(/^\uFEFF/, ''));
const projectId = '820785472956709728';
const action = process.argv[2];
const code = process.argv[3];
let state;
try { state = await read(statePath); } catch (error) { if (error.code !== 'ENOENT') throw error; }
if (action === 'design-system') {
  if (state?.designSystemIntent && !state.designSystem) throw new Error('Uncertain design-system creation; inspect project before retrying');
  const common = await fs.readFile(path.join(directory, 'common.prompt.txt'), 'utf8');
  const tokens = await fs.readFile('frontend/src/design-tokens.css');
  state ??= { projectId, sourceCommit: execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8' }).trim(),
    tokenSha256: createHash('sha256').update(tokens).digest('hex'),
    connection: { transport: 'magpie_hub', upstream: 'https://stitch.googleapis.com/mcp', readOnlyProjectSucceeded: true },
    screens: {}, status: 'stitch_proposal_in_progress', figmaSynchronized: false, vueModified: false };
  const designSystem = { displayName: '掌柜智元 · Precision Blue · c883af2', theme: {
    colorMode: 'LIGHT', headlineFont: 'NOTO_SANS', bodyFont: 'NOTO_SANS', labelFont: 'NOTO_SANS',
    roundness: 'ROUND_TWELVE', customColor: '#2563EB', overridePrimaryColor: '#2563EB',
    overrideNeutralColor: '#F8FAFC', overrideSecondaryColor: '#475569', designMd: common,
    typography: { heading: { fontFamily: 'Noto Sans SC', fontSize: '24px', fontWeight: '500', lineHeight: '34px' },
      body: { fontFamily: 'Noto Sans SC', fontSize: '16px', fontWeight: '400', lineHeight: '26px' },
      metadata: { fontFamily: 'Noto Sans SC', fontSize: '13px', fontWeight: '400', lineHeight: '20px' } },
    spacing: { control: '8px', card: '24px', section: '24px' },
  } };
  if (!state.designSystem) {
    state.designSystemIntent = true;
    await saveJson(statePath, state);
    const created = await call('google-stitch__create_design_system', { projectId, designSystem });
    if (!created.name?.startsWith('assets/')) throw new Error('Unknown design-system creation response; inspect before retrying');
    state.designSystem = created.name;
    await saveJson(statePath, state);
  }
  await call('google-stitch__update_design_system', { projectId, name: state.designSystem, designSystem });
  const systems = await call('google-stitch__list_design_systems', { projectId });
  const verified = systems.designSystems.find(item => item.name === state.designSystem);
  if (verified?.designSystem?.theme?.customColor !== '#2563EB') throw new Error('Design-system readback mismatch');
  state.fontSubstitution = 'Stitch enum NOTO_SANS, requested Noto Sans SC for Chinese; final font fidelity pending visual review';
  state.logo = { source: 'frontend/public/zhanggui-icon.png', stitchUse: 'explicit_placeholder', figmaReplacementRequired: true };
  await saveJson(statePath, state);
  console.log(JSON.stringify({ projectId, designSystem: state.designSystem, primaryReadback: '#2563EB' }));
} else if (action === 'prepare') {
  if (!['A', 'B1', 'B2'].includes(code) || !state?.designSystem) throw new Error('Invalid screen or missing design system');
  if (state.screens[code]?.submissionIntent) throw new Error('Do not resubmit; collect or inspect existing screens');
  const previous = await call('google-stitch__list_screens', { projectId });
  await saveJson(path.join(directory, `${code}-screens-before.json`), previous);
  const prompt = await fs.readFile(path.join(directory, 'common.prompt.txt'), 'utf8') + '\n\n' + await fs.readFile(path.join(directory, code + '.prompt.txt'), 'utf8');
  const request = { jsonrpc: '2.0', id: `round2-${code}-20261205`, method: 'tools/call', params: {
    name: 'google-stitch__generate_screen_from_text', arguments: {
      projectId, designSystem: state.designSystem, deviceType: code === 'B1' ? 'TABLET' : 'DESKTOP',
      modelId: 'GEMINI_3_8_FLASH', prompt,
    },
  } };
  await saveJson(path.join(directory, code + '-request.json'), request);
  state.screens[code] = { submissionIntent: true, promptSha256: createHash('sha256').update(prompt).digest('hex'),
    expectedDimensions: code === 'A' ? [1440, 900] : code === 'B1' ? [760, 900] : [1280, 800], status: 'request_prepared' };
  await saveJson(statePath, state);
  console.log(JSON.stringify({ code, request: `design/round2-layout/${code}-request.json` }));
} else if (action === 'prepare-edit') {
  if (state.refinementIntent) throw new Error('Do not resubmit refinement; inspect existing response');
  const selectedScreenIds = ['A', 'B1', 'B2'].map(key => state.screens[key].screenId);
  const request = { jsonrpc: '2.0', id: 'round2-refine-20261205', method: 'tools/call', params: {
    name: 'google-stitch__edit_screens', arguments: { projectId, selectedScreenIds,
      modelId: 'GEMINI_3_8_FLASH', prompt: await fs.readFile(path.join(directory, 'refine.prompt.txt'), 'utf8') },
  } };
  await saveJson(path.join(directory, 'refine-request.json'), request);
  await saveJson(path.join(directory, 'first-proposals.json'), state.screens);
  state.refinementIntent = true;
  await saveJson(statePath, state);
  console.log(JSON.stringify({ selectedScreenIds, refinementPrepared: true }));
} else if (action === 'collect' || action === 'collect-edit') {
  const response = await read(path.join(directory, (action === 'collect-edit' ? 'refine' : code) + '-response.json'));
  if (response.error || response.result?.isError) throw new Error('Generation failed; inspect failure layer');
  let payload = response.result?.structuredContent;
  if (!payload) payload = JSON.parse(response.result.content.filter(item => item.type === 'text').map(item => item.text).join('\n'));
  const screens = [];
  function visit(value) {
    if (!value || typeof value !== 'object') return;
    if (typeof value.name === 'string' && value.name.startsWith(`projects/${projectId}/screens/`) && value.htmlCode && value.screenshot) screens.push(value);
    else for (const child of Object.values(value)) if (typeof child === 'object') visit(child);
  }
  visit(payload);
  if (!screens.length) throw new Error('No screens in response; inspect existing operation instead of resubmitting');
  if (action === 'collect-edit' && screens.length !== 3) throw new Error('Unexpected refined screen count; inspect response');
  const seen = new Set();
  for (const screen of action === 'collect-edit' ? screens : screens.slice(0, 1)) {
  const matchedCode = action === 'collect' ? code : /B.?2|客服/.test(screen.title) ? 'B2' : /B.?1|紧凑|760/.test(screen.title) ? 'B1' : /三栏|停靠/.test(screen.title) ? 'A' : null;
  if (!matchedCode || seen.has(matchedCode)) throw new Error('Ambiguous refined screen mapping');
  seen.add(matchedCode);
  const stored = { screenId: screen.id ?? screen.name.split('/').at(-1), name: screen.name,
    title: screen.title, width: screen.width, height: screen.height, status: 'generated_pending_visual_review' };
  for (const [field, extension] of [['htmlCode', 'html'], ['screenshot', 'png']]) {
    const resource = screen[field].name;
    if (!resource.startsWith(`projects/${projectId}/files/`)) throw new Error('Unexpected asset resource');
    const downloaded = await call('google-stitch__download_file', { name: resource });
    const bytes = field === 'htmlCode' ? Buffer.from(downloaded.html, 'utf8') : Buffer.from(downloaded.image, 'base64');
    const file = matchedCode + '-' + stored.screenId + '.' + extension;
    await fs.writeFile(path.join(directory, file), bytes);
    stored[field] = file;
    stored[field + 'Sha256'] = createHash('sha256').update(bytes).digest('hex');
  }
  state.screens[matchedCode] = { ...state.screens[matchedCode], ...stored };
  await saveJson(statePath, state);
  console.log(JSON.stringify({ code: matchedCode, ...stored }));
  }
} else if (action === 'review-complete') {
  const review = await read(path.join(directory, 'review.json'));
  for (const key of ['A', 'B1', 'B2']) {
    if (state.screens[key].screenId !== review.refinedScreens[key]) throw new Error('Review refers to a different screen');
    state.screens[key].status = 'visually_reviewed_pending_figma_cleanup';
    state.screens[key].targetLogicalDimensions = state.screens[key].expectedDimensions;
    state.screens[key].rasterExportDimensions = [Number(state.screens[key].width), Number(state.screens[key].height)];
  }
  state.status = review.status;
  state.review = 'review.json';
  state.figmaSynchronized = false;
  state.vueModified = false;
  state.originalPdfOrBusinessDataUploaded = false;
  await saveJson(statePath, state);
  console.log(JSON.stringify({ projectId, status: state.status, screens: Object.fromEntries(Object.entries(state.screens).map(([key,value]) => [key,value.screenId])) }));
} else throw new Error('Unknown action');
