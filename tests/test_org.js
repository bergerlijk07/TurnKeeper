// Run with: node --test tests/test_org.js
const test = require('node:test');
const assert = require('node:assert');
const { fetchOrg, checkKey, csv } = require('../org');
const { render } = require('../dashboard');

const now = new Date(Date.UTC(2026, 11, 30, 12));
const actor = { type: 'user_actor', user_id: 'user_1', email_address: 'ana@example.com', name: '<b>Ana' };
const answer = (status, body, headers = {}) => ({ status, headers, body: JSON.stringify(body) });

function api(url) {
  const { pathname, searchParams } = new URL(url, 'https://api.anthropic.com');
  const report = pathname.split('/').pop();
  const groups = searchParams.getAll('group_by[]');
  if (report === 'summaries') {
    return answer(200, { data: [{ starting_at: '2026-12-29T00:00:00Z', assigned_seat_count: 10, daily_active_user_count: 2,
      weekly_active_user_count: 4, monthly_active_user_count: 5, monthly_adoption_rate: 50 }] });
  }
  if (report === 'users') {
    const second = searchParams.get('page');
    return answer(200, { next_page: second ? null : 'two', data: [{
      user: second ? { id: 'user_2', email_address: '=cmd@example.com' } : { id: 'user_1', email_address: 'ana@example.com' },
      chat_metrics: { message_count: 3 }, chat_cowork_unified_metrics: { chat: { message_count: 2 } },
      claude_code_metrics: { core_metrics: { distinct_session_count: 1, commit_count: 4, pull_request_count: 1, lines_of_code: { added_count: 20 } } },
    }] });
  }
  if (report === 'usage') return answer(200, { has_more: false, data: [{ group: { actor }, usage: { total_tokens: 1500 } }] });
  if (groups.includes('actor')) {
    return answer(200, { has_more: false, data_refreshed_at: '2026-12-30T08:00:00Z', data: [
      { group: { actor, product: 'claude_code' }, cost: { amount: '1250.000000' } },
      { group: { actor: { type: 'api_actor' }, product: 'chat' }, cost: { amount: '50' } }] });
  }
  return answer(200, { has_more: false, data: [{ starting_at: '2026-12-29T00:00:00Z', group: { model: 'claude-x' }, cost: { amount: '1300' } }] });
}

test('adds up every user across pages and reports', async () => {
  const urls = [];
  const org = await fetchOrg('secret-key', { now, send: (url) => { urls.push(url); return api(url); } });
  assert.strictEqual(org.users.length, 2);
  assert.strictEqual(org.messages, 10);
  assert.strictEqual(org.commits, 8);
  assert.strictEqual(org.tokens, 1500);
  assert.strictEqual(org.cost, 13);
  assert.strictEqual(org.unassigned, 0.5);
  assert.deepStrictEqual([org.users[0].email, org.users[0].cost], ['ana@example.com', 12.5]);
  assert.strictEqual(org.latest.seats, 10);
  assert.strictEqual(org.from, '2026-11-30');
  assert.ok(urls.every((url) => url.startsWith('/v1/organizations/analytics/') && !url.includes('secret-key')));
});

test('keeps the reports that work and waits out a rate limit', async () => {
  let limited = true;
  const send = (url) => {
    if (url.includes('/cost?') || url.includes('/usage?')) return answer(400, { error: { message: 'not available' } });
    if (limited) { limited = false; return answer(429, {}, { 'retry-after': '1' }); }
    return api(url);
  };
  const org = await fetchOrg('k', { now, send, pause: async () => {} });
  assert.strictEqual(org.cost, null);
  assert.strictEqual(org.messages, 10);
  assert.strictEqual(org.problems.length, 4);
});

test('a refused key is an error', async () => {
  const send = () => answer(403, { error: { message: 'Missing required scopes' } });
  await assert.rejects(checkKey('k', { now, send }), /Missing required scopes/);
  await assert.rejects(fetchOrg('k', { now, send }), { status: 403 });
});

test('the tab escapes names and the export cannot run formulas', async () => {
  const data = await fetchOrg('k', { now, send: api });
  const html = render({ total: 0, days: {} }, {}, {}, now, {}, [], {}, { tab: 'org', org: { connected: true, data } });
  assert.ok(html.includes('ana@example.com') && html.includes('&lt;b&gt;Ana') && html.includes('$13.00'));
  assert.ok(!html.includes('<script') && !html.includes('NaN') && !html.includes('undefined'));
  assert.ok(!html.includes('Latest chat'));
  assert.ok(csv(data).includes("'=cmd@example.com"));
  const off = render({ total: 0, days: {} }, {}, {}, now, {}, [], {}, { tab: 'org', org: {} });
  assert.ok(off.includes('Connect your organization'));
});
