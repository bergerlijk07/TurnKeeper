// Run with: node --test tests/test_dashboard.js
const test = require('node:test');
const assert = require('node:assert');
const { render } = require('../dashboard');

const now = new Date(2026, 11, 28, 12);
const chat = {
  updated: '2026-12-28T10:00:00', project: '/x/demo', tool: 'claude', turns: 3, tokens: 5000, cost: 1.5,
  detail: {
    read: 1, write: 0.3, output: 0.2, input: 0, peak: 180000, models: { 'claude-<b>': 1.5 },
    days: { '2026-12-28': [5000, 1.5, 1, 0], '2026-12-20': [1000, 3, 0, 0] },
    tools: { '<script>alert(1)</script>': 2 }, timeline: [1000, 180000],
  },
};

test('draws the charts and escapes names', () => {
  const html = render({ total: 3, days: { '2026-12-28': { claude: 3 } } }, { a: chat }, { contextWarn: 150000 }, now);
  for (const title of ['last 13 weeks', 'Cost per day', 'Tokens per day', 'Cost by token type', 'Cost by model',
    'Context per reply', 'Most used tools', 'week on week']) assert.ok(html.includes(title), title);
  assert.ok(html.includes('↓ 50%'));
  assert.ok(!html.includes('<script') && !html.includes('<b>:'));
  assert.ok(!html.includes('NaN') && !html.includes('undefined'));
});

test('copes with no chats and with chats recorded before the charts', () => {
  for (const sessions of [{}, { a: { updated: '2026-12-28T10:00:00', turns: 1, detail: {} } }, { a: { turns: 1 } }]) {
    const html = render({ total: 0, days: {} }, sessions, {}, now);
    assert.ok(!html.includes('NaN') && !html.includes('undefined'));
  }
});

test('shows Copilot context, plan limits and the month against a budget', () => {
  const copilot = { updated: '2026-12-28T11:00:00', project: '/x/demo', tool: 'copilot', turns: 1, tokens: 1000, cost: 0.5,
    detail: { peak: 900, breakdown: [['<i>Tools', 48]], days: { '2026-12-28': [1000, 0.5, 0, 0] } } };
  const plan = { five_hour: { used_percentage: 85, resets_at: now.getTime() / 1000 + 60 },
    seven_day: { used_percentage: 99, resets_at: 1 } };
  const html = render({ total: 0, days: {} }, { b: copilot }, { monthlyBudget: 10 }, now, plan);
  for (const text of ['What fills your Copilot context', '5-hour limit', '85%', 'This month', 'Budget $10']) {
    assert.ok(html.includes(text), text);
  }
  assert.ok(!html.includes('<i>Tools') && !html.includes('<span>7-day limit'));
  assert.ok(!html.includes('NaN') && !html.includes('undefined'));
});

test('lists tool calls newest first and escapes them', () => {
  const calls = [{ time: '2026-12-28T10:00:01', agent: 'claude', project: '/x/demo', tool: 'Read', target: 'first.py' },
    { time: '2026-12-28T10:00:02', agent: 'copilot', project: '/x/demo', tool: '<b>run', target: '<script>x' }];
  const html = render({ total: 0, days: {} }, {}, {}, now, {}, calls);
  assert.ok(html.indexOf('&lt;b&gt;run') < html.indexOf('first.py'));
  assert.ok(!html.includes('<script') && !html.includes('undefined'));
});
