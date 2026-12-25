import fs from 'node:fs/promises';
import { hub } from './public-access/managed-hub.mjs';

const result = await hub('tools/call', {
  name: 'chrome-devtools__evaluate_script',
  arguments: {
    pageId: 2,
    waitForStableDom: false,
    function: String(async () => {
      const report = { scope: 'authenticated_browser_http', checks: [], sessions: [], runs: [], cleanup: [] };
      const request = async (path, method = 'GET', body, headers = {}) => {
        const response = await fetch('/backend/api/v1' + path, {
          method, headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...headers },
          ...(body ? { body: JSON.stringify(body) } : {}), signal: AbortSignal.timeout(20000),
        });
        const text = await response.text();
        let value;
        try { value = JSON.parse(text); } catch { value = text; }
        return { status: response.status, value };
      };
      const check = (id, passed, evidence) => report.checks.push({ id, status: passed ? 'passed' : 'failed', evidence });
      try {
        for (let index = 0; index < 2; index++) {
          const response = await request('/sessions', 'POST', { mode: 'analytics' });
          if (response.status !== 200 || !response.value.session_id) throw new Error('session_creation_failed');
          report.sessions.push(response.value.session_id);
        }
        const payload = { query: '查询订单总数', mode: 'analytics', idempotency_key: 'queue_matrix_' + crypto.randomUUID() };
        const path = '/sessions/' + report.sessions[0] + '/runs';
        const first = await request(path, 'POST', payload);
        if (first.status !== 200 || !first.value.run_id) throw new Error('run_creation_failed');
        report.runs.push(first.value.run_id);
        const replay = await request(path, 'POST', payload);
        check('TC-IC-01', replay.status === 200 && replay.value.run_id === first.value.run_id, { first, replay });
        const changed = await request(path, 'POST', { ...payload, query: '查询商品总数' });
        check('TC-IC-02.changed_query', changed.status === 409 && changed.value.error?.code === 'IDEMPOTENCY_CONFLICT', changed);
        const crossed = await request('/sessions/' + report.sessions[1] + '/runs', 'POST', payload);
        check('TC-IC-02.cross_session', crossed.status === 409 && crossed.value.error?.code === 'IDEMPOTENCY_CONFLICT', crossed);
        const invalid = await request('/runs/' + first.value.run_id + '/events', 'GET', undefined, { 'Last-Event-ID': 'invalid' });
        check('TC-EB-05.invalid_cursor', invalid.status === 400 && invalid.value.error?.code === 'INVALID_CURSOR', invalid);
      } catch (error) {
        report.error = error.message;
      } finally {
        for (const runId of report.runs) report.cleanup.push({ run_id: runId, response: await request('/runs/' + runId + '/cancel', 'POST') });
        for (const sessionId of report.sessions) report.cleanup.push({ session_id: sessionId, response: await request('/sessions/' + sessionId, 'DELETE') });
      }
      report.status = report.error || report.checks.some(item => item.status === 'failed') ? 'failed' : 'passed';
      return report;
    }),
  },
});
await fs.writeFile('.deploy/queue-acceptance/20261224/browser-idempotency.json', JSON.stringify(result, null, 2));
console.log(JSON.stringify(result));
