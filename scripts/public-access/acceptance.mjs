import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const requiredChecks = Object.freeze([
  'dns_tls', 'invited_login', 'denied_anonymous', 'revoked_session', 'vercel_bypass_denied', 'origin_bypass_denied',
  'published_asset_hashes', 'business_identity_and_readonly', 'sse', 'tunnel_stop_fail_closed', 'repeated_start',
  'scoped_stop_data_preserved', 'turnstile_success', 'turnstile_missing_rejected', 'turnstile_replay_rejected',
  'turnstile_action_hostname_rejected', 'stream_reauthorization',
  'chat_without_rechallenge',
]);

export function validateEvidence(evidence, expected) {
  if (evidence.stackFingerprint !== expected.stackFingerprint || evidence.vercelDeploymentId !== expected.vercelDeploymentId) {
    throw new Error('验收证据与当前源码或部署不一致。');
  }
  const timestamp = Date.parse(evidence.executedAt);
  if (typeof evidence.operator !== 'string' || !evidence.operator.trim() || !Number.isFinite(timestamp) || timestamp > Date.now() + 60000) {
    throw new Error('需要实际验收人员及有效执行时间。');
  }
  for (const name of requiredChecks) {
    const item = evidence.checks?.[name];
    if (item?.status !== 'passed' || typeof item.evidence !== 'string' || !item.evidence.trim()) {
      throw new Error('缺少已执行且有依据的验收项：' + name);
    }
    if (['invited_login', 'revoked_session', 'turnstile_success'].includes(name) && item.method !== 'human_browser') {
      throw new Error('不能以合成身份或测试密钥替代真实公网验收：' + name);
    }
  }
  return { approved: true, checked: requiredChecks.length };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const [evidencePath, stackFingerprint, vercelDeploymentId] = process.argv.slice(2);
    if (!evidencePath || !stackFingerprint || !vercelDeploymentId) throw new Error('缺少验收文件或当前发布标识。');
    const evidence = JSON.parse(await fs.readFile(evidencePath, 'utf8'));
    console.log(JSON.stringify(validateEvidence(evidence, { stackFingerprint, vercelDeploymentId })));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
