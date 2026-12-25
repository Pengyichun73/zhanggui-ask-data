import fs from 'node:fs/promises';
import { hub } from './public-access/managed-hub.mjs';

const pageId = Number(process.env.QUEUE_BROWSER_PAGE_ID || 2);
const output = process.env.QUEUE_BROWSER_REPORT || '.deploy/queue-acceptance/20261224/browser-hitl.json';
const result = await hub('tools/call', {
  name: 'chrome-devtools__evaluate_script',
  arguments: {
    pageId, waitForStableDom: false,
    function: String(async () => {
      if (location.origin !== 'https://ask.takagihub.online') throw new Error('unexpected_origin');
      const report = { scope: 'authenticated_browser_service_hitl', checks: [], runs: [], cleanup: [] };
      const request = async (path, method = 'GET', body) => {
        const response = await fetch('/backend/api/v1' + path, {
          method, headers: body ? { 'Content-Type': 'application/json' } : {},
          ...(body ? { body: JSON.stringify(body) } : {}), signal: AbortSignal.timeout(15000),
        });
        const text = await response.text();
        let value;
        try { value = JSON.parse(text); } catch { value = text; }
        return { status: response.status, value };
      };
      const check = (id, passed, evidence) => report.checks.push({ id, status: passed ? 'passed' : 'failed', evidence });
      try {
        const identity = await request('/auth/me');
        if (identity.status !== 200) throw new Error('authenticated_session_required');
        const created = await request('/sessions', 'POST', { mode: 'service' });
        if (created.status !== 200) throw new Error('session_creation_failed');
        report.session_id = created.value.session_id;
        const path = '/sessions/' + report.session_id;
        const payload = { mode: 'service', query: '请查询我的订单物流状态', idempotency_key: 'queue_hitl_' + crypto.randomUUID() };
        const submitted = await request(path + '/runs', 'POST', payload);
        if (submitted.status !== 200) throw new Error('run_creation_failed');
        const runId = submitted.value.run_id;
        report.runs.push(runId);
        let task;
        for (let attempt = 0; attempt < 25; attempt++) {
          task = await request('/runs/' + runId);
          if (['waiting_input', 'completed', 'failed', 'cancelled', 'interrupted'].includes(task.value.status)) break;
          await new Promise(resolve => setTimeout(resolve, 400));
        }
        report.task = task;
        const detail = await request(path);
        report.session = detail;
        const pending = detail.value.pending_input || detail.value.state?.pending_input || detail.value.state_json?.pending_input;
        check('service_waiting_input', task.value.status === 'waiting_input' && Boolean(pending?.id), { task_status: task.value.status, pending });
        if (!pending?.id) throw new Error('waiting_input_precondition_missing');
        const waitingStream = await request('/runs/' + runId + '/events');
        check('waiting_input_sse_closes', waitingStream.status === 200 && typeof waitingStream.value === 'string'
          && waitingStream.value.includes('run.waiting_input') && waitingStream.value.includes('content.completed'), waitingStream);
        const blocked = await request(path + '/runs', 'POST', { ...payload, idempotency_key: 'queue_blocked_' + crypto.randomUUID() });
        if (blocked.status === 200 && blocked.value.run_id) report.runs.push(blocked.value.run_id);
        check('service_pending_blocks_new_run', blocked.status === 409 && blocked.value.error?.code === 'PENDING_SERVICE_INPUT', blocked);
        const stale = await request(path + '/inputs/' + pending.id + '/abandon', 'POST', {
          interaction_id: pending.id, interaction_version: pending.version + 1,
        });
        check('stale_abandon_rejected', stale.status === 409 && stale.value.error?.code === 'STALE_INPUT', stale);
        const abandoned = await request(path + '/inputs/' + pending.id + '/abandon', 'POST', {
          interaction_id: pending.id, interaction_version: pending.version,
        });
        const finalTask = await request('/runs/' + runId);
        const finalSession = await request(path);
        check('service_abandon_clears_pending', abandoned.status === 200 && finalTask.value.status === 'cancelled'
          && finalTask.value.error?.code === 'INPUT_ABANDONED' && finalSession.value.pending_input == null,
        { abandoned, task: finalTask, session: finalSession });
        const next = await request(path + '/runs', 'POST', { ...payload, idempotency_key: 'queue_after_abandon_' + crypto.randomUUID() });
        check('new_run_after_abandon', next.status === 200 && Boolean(next.value.run_id), next);
        if (next.status !== 200 || !next.value.run_id) throw new Error('new_run_after_abandon_failed');
        report.runs.push(next.value.run_id);
        let nextTask;
        for (let attempt = 0; attempt < 25; attempt++) {
          nextTask = await request('/runs/' + next.value.run_id);
          if (['waiting_input', 'completed', 'failed', 'cancelled', 'interrupted'].includes(nextTask.value.status)) break;
          await new Promise(resolve => setTimeout(resolve, 400));
        }
        const cancelled = await request('/runs/' + next.value.run_id + '/cancel', 'POST');
        const afterCancel = await request(path);
        const cancelledTask = await request('/runs/' + next.value.run_id);
        check('waiting_input_cancel_clears_pending', nextTask.value.status === 'waiting_input'
          && cancelled.status === 200 && cancelledTask.value.status === 'cancelled'
          && afterCancel.value.pending_input == null,
        { before: nextTask.value.status, cancelled, after: cancelledTask, pending_input: afterCancel.value.pending_input });
        const resumeStart = await request(path + '/runs', 'POST', { ...payload, idempotency_key: 'queue_resume_start_' + crypto.randomUUID() });
        if (resumeStart.status !== 200 || !resumeStart.value.run_id) throw new Error('resume_precondition_run_failed');
        report.runs.push(resumeStart.value.run_id);
        for (let attempt = 0; attempt < 25; attempt++) {
          const current = await request('/runs/' + resumeStart.value.run_id);
          if (['waiting_input', 'completed', 'failed', 'cancelled', 'interrupted'].includes(current.value.status)) break;
          await new Promise(resolve => setTimeout(resolve, 400));
        }
        const resumeSession = await request(path);
        const interaction = resumeSession.value.pending_input;
        const selection = resumeSession.value.service?.options?.[0]?.value;
        if (!interaction?.id || !selection) throw new Error('resume_selection_unavailable');
        const input = { interaction_id: interaction.id, interaction_version: interaction.version,
          text: selection, idempotency_key: 'queue_resume_' + crypto.randomUUID() };
        const staleInput = await request(path + '/inputs', 'POST', { ...input, interaction_version: interaction.version + 1 });
        check('stale_submit_rejected', staleInput.status === 409 && staleInput.value.error?.code === 'STALE_INPUT', staleInput);
        const resumed = await request(path + '/inputs', 'POST', input);
        if (resumed.status !== 200 || !resumed.value.run_id) throw new Error('resume_submission_failed');
        report.runs.push(resumed.value.run_id);
        let resumedTask;
        for (let attempt = 0; attempt < 25; attempt++) {
          resumedTask = await request('/runs/' + resumed.value.run_id);
          if (['waiting_input', 'completed', 'failed', 'cancelled', 'interrupted'].includes(resumedTask.value.status)) break;
          await new Promise(resolve => setTimeout(resolve, 400));
        }
        const resumedSession = await request(path);
        const stream = await request('/runs/' + resumed.value.run_id + '/events');
        check('valid_submit_completes_with_sse', resumedTask.value.status === 'completed'
          && resumedSession.value.pending_input == null && stream.status === 200
          && typeof stream.value === 'string' && stream.value.includes('run.completed'),
        { resumed, task: resumedTask, pending_input: resumedSession.value.pending_input, stream });
      } catch (error) { report.error = error.message; }
      finally {
        for (const runId of report.runs) {
          report.cleanup.push({ run_id: runId, cancel: await request('/runs/' + runId + '/cancel', 'POST'), final: await request('/runs/' + runId) });
        }
        if (report.session_id) report.cleanup.push({ session_id: report.session_id, soft_delete: await request('/sessions/' + report.session_id, 'DELETE') });
      }
      report.status = !report.error && report.checks.length === 9 && report.checks.every(item => item.status === 'passed') ? 'passed' : 'failed';
      return report;
    }),
  },
});
await fs.writeFile(output, JSON.stringify(result, null, 2));
console.log(JSON.stringify(result));
