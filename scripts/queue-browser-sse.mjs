import fs from 'node:fs/promises';
import { hub } from './public-access/managed-hub.mjs';

const result = await hub('tools/call', {
  name: 'chrome-devtools__evaluate_script',
  arguments: {
    pageId: 2, waitForStableDom: false,
    function: String(async () => {
      const report = { scope: 'authenticated_browser_sse', checks: [], cleanup: [] };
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
      const parse = text => text.replaceAll('\r\n', '\n').split('\n\n').filter(chunk => chunk.includes('data:'))
        .map(chunk => {
          const lines = chunk.split('\n');
          return { id: Number(lines.find(line => line.startsWith('id:')).slice(3).trim()),
            packet: JSON.parse(lines.filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n')) };
        });
      const check = (id, passed, evidence) => report.checks.push({ id, status: passed ? 'passed' : 'failed', evidence });
      try {
        const session = await request('/sessions', 'POST', { mode: 'analytics' });
        if (session.status !== 200) throw new Error('session_creation_failed');
        report.session_id = session.value.session_id;
        const run = await request('/sessions/' + report.session_id + '/runs', 'POST', {
          mode: 'analytics', query: '按季度查询订单总数', idempotency_key: 'queue_sse_' + crypto.randomUUID(),
        });
        if (run.status !== 200) throw new Error('run_creation_failed');
        report.run_id = run.value.run_id;
        let current;
        for (let index = 0; index < 30; index++) {
          current = await request('/runs/' + report.run_id);
          if (['completed', 'failed', 'cancelled', 'interrupted', 'waiting_input'].includes(current.value.status)) break;
          await new Promise(resolve => setTimeout(resolve, 500));
        }
        report.task = { status: current.value.status, error: current.value.error };
        if (!['completed', 'failed', 'cancelled', 'interrupted', 'waiting_input'].includes(current.value.status)) throw new Error('terminal_timeout');
        const full = await request('/runs/' + report.run_id + '/events');
        if (full.status !== 200 || typeof full.value !== 'string') throw new Error('event_stream_unavailable');
        const events = parse(full.value);
        report.events = events;
        check('event_sequence', events.length > 1 && events.every((event, index) => event.id === event.packet.sequence && (!index || events[index - 1].id < event.id)), events.map(event => event.id));
        if (events.length < 2) throw new Error('insufficient_event_sample');
        const cursor = events[Math.floor(events.length / 2)].id;
        const resumed = await request('/runs/' + report.run_id + '/events', 'GET', undefined, { 'Last-Event-ID': String(cursor) });
        const remainder = resumed.status === 200 && typeof resumed.value === 'string' ? parse(resumed.value) : [];
        check('TC-EB-05.valid_resume', resumed.status === 200 && JSON.stringify(remainder) === JSON.stringify(events.filter(event => event.id > cursor)), { cursor, sequences: remainder.map(event => event.id) });
        const exhausted = await request('/runs/' + report.run_id + '/events', 'GET', undefined, { 'Last-Event-ID': String(events.at(-1).id) });
        check('TC-EB-05.exhausted', exhausted.status === 200 && exhausted.value === '', { status: exhausted.status, empty: exhausted.value === '' });
      } catch (error) { report.error = error.message; }
      finally {
        if (report.run_id) report.cleanup.push(await request('/runs/' + report.run_id + '/cancel', 'POST'));
        if (report.session_id) report.cleanup.push(await request('/sessions/' + report.session_id, 'DELETE'));
      }
      report.status = report.error || report.checks.some(item => item.status === 'failed') ? 'failed' : 'passed';
      return report;
    }),
  },
});
await fs.writeFile('.deploy/queue-acceptance/20261224/browser-sse.json', JSON.stringify(result, null, 2));
console.log(JSON.stringify(result));
