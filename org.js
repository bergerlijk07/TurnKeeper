// Usage across a Claude Enterprise organization, from the Claude Enterprise Analytics API.
// Needs an Analytics API key (read:analytics). The only part of TurnKeeper that uses the network.
const https = require('https');

const HOST = 'api.anthropic.com';
const DAYS = 30; // the cost and usage reports span at most 31 days
const BASE = '/v1/organizations/analytics';

const num = (value) => Number(value) || 0;
const day = (date) => date.toISOString().slice(0, 10);
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// One GET. The key goes only in a header, and only to api.anthropic.com.
function request(key, url) {
  return new Promise((resolve, reject) => {
    const req = https.get({
      host: HOST,
      path: url,
      headers: {
        'x-api-key': key,
        'anthropic-version': '2026-10-21',
        'anthropic-beta': 'analytics-usage-cost-2026-08-24',
        'user-agent': 'TurnKeeper',
      },
    }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (chunk) => { body += chunk; });
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body }));
    });
    req.on('error', reject);
    req.setTimeout(30000, () => req.destroy(new Error('the request timed out')));
  });
}

async function getJson(send, url, pause = wait) {
  for (let attempt = 0; ; attempt += 1) {
    const res = await send(url);
    // 60 requests a minute are shared by the whole organization.
    if (res.status === 429 && attempt < 3) {
      await pause(1000 * Math.min(60, num(res.headers && res.headers['retry-after']) || 15));
      continue;
    }
    let data;
    try { data = JSON.parse(res.body); } catch { data = {}; }
    if (res.status === 200) return data;
    const error = new Error((data.error && data.error.message) || `request failed (${res.status})`);
    error.status = res.status;
    throw error;
  }
}

// Every row of a paged list.
async function all(send, path, params, pause) {
  const rows = [];
  let refreshed = '';
  let page = '';
  do {
    const query = new URLSearchParams(params);
    if (page) query.set('page', page);
    const data = await getJson(send, `${BASE}/${path}?${query}`, pause);
    rows.push(...(data.data || []));
    refreshed = data.data_refreshed_at || refreshed;
    page = data.has_more === false ? '' : data.next_page;
  } while (page);
  return { rows, refreshed };
}

// Amounts are decimal strings in cents.
const dollars = (row) => num(row.cost && row.cost.amount) / 100;

function person(people, id, email, name) {
  if (!people.has(id)) {
    people.set(id, { id, email: '', name: '', messages: 0, codeSessions: 0, commits: 0, pullRequests: 0,
      linesAdded: 0, coworkSessions: 0, tokens: 0, cost: 0, lastActive: '' });
  }
  const found = people.get(id);
  found.email = found.email || email || '';
  found.name = found.name || name || '';
  return found;
}

// Turns the API's rows into what the tab shows. A report that failed is left as null.
function summarize({ summaries, users, costs, models, daily, usage }) {
  const people = new Map();
  for (const row of (users && users.rows) || []) {
    if (!row.user) continue;
    const entry = person(people, row.user.id, row.user.email_address);
    const chat = row.chat_metrics || {};
    const unified = row.chat_cowork_unified_metrics || {};
    const code = (row.claude_code_metrics && row.claude_code_metrics.core_metrics) || {};
    entry.messages += num(chat.message_count) + num(unified.chat && unified.chat.message_count);
    entry.codeSessions += num(code.distinct_session_count);
    entry.commits += num(code.commit_count);
    entry.pullRequests += num(code.pull_request_count);
    entry.linesAdded += num(code.lines_of_code && code.lines_of_code.added_count);
    entry.coworkSessions += num(row.cowork_metrics && row.cowork_metrics.distinct_session_count)
      + num(unified.sessions && unified.sessions.distinct_session_count);
    entry.lastActive = row.last_activity_date || entry.lastActive;
  }

  const products = new Map();
  const add = (map, key, value) => map.set(key, (map.get(key) || 0) + value);
  let cost = 0;
  let unassigned = 0; // API keys, service accounts and anything with no identity
  for (const row of (costs && costs.rows) || []) {
    const spent = dollars(row);
    const actor = row.group && row.group.actor;
    cost += spent;
    add(products, (row.group && row.group.product) || 'other', spent);
    if (actor && actor.type === 'user_actor') person(people, actor.user_id, actor.email_address, actor.name).cost += spent;
    else unassigned += spent;
  }
  let tokens = 0;
  for (const row of (usage && usage.rows) || []) {
    const used = num(row.usage && row.usage.total_tokens);
    const actor = row.group && row.group.actor;
    tokens += used;
    if (actor && actor.type === 'user_actor') person(people, actor.user_id, actor.email_address, actor.name).tokens += used;
  }

  const byModel = new Map();
  for (const row of (models && models.rows) || []) add(byModel, (row.group && row.group.model) || 'not tied to a model', dollars(row));
  const byDay = new Map();
  for (const row of (daily && daily.rows) || []) add(byDay, String(row.starting_at).slice(0, 10), dollars(row));

  const series = [...((summaries && summaries.rows) || [])].sort((a, b) => String(a.starting_at).localeCompare(String(b.starting_at)));
  const last = series[series.length - 1];
  const ranked = (map) => [...map].sort((a, b) => b[1] - a[1]);
  const list = [...people.values()].sort((a, b) => b.cost - a.cost || b.messages - a.messages
    || b.codeSessions - a.codeSessions || a.email.localeCompare(b.email));
  const total = (key) => (users ? list.reduce((sum, entry) => sum + entry[key], 0) : null);

  return {
    latest: last ? {
      date: String(last.starting_at).slice(0, 10),
      seats: last.assigned_seat_count,
      daily: last.daily_active_user_count,
      weekly: last.weekly_active_user_count,
      monthly: last.monthly_active_user_count,
      adoption: last.monthly_adoption_rate,
    } : null,
    activeByDay: series.map((row) => [String(row.starting_at).slice(0, 10), num(row.daily_active_user_count)]),
    cost: costs ? cost : null,
    unassigned,
    tokens: usage ? tokens : null,
    messages: total('messages'),
    codeSessions: total('codeSessions'),
    commits: total('commits'),
    pullRequests: total('pullRequests'),
    linesAdded: total('linesAdded'),
    coworkSessions: total('coworkSessions'),
    products: ranked(products),
    models: ranked(byModel),
    costByDay: [...byDay].sort(),
    users: list,
    refreshed: (costs && costs.refreshed) || (usage && usage.refreshed) || '',
  };
}

// The last 30 full days. `send` and `pause` are replaced in tests.
async function fetchOrg(key, { now = new Date(), send = (url) => request(key, url), pause } = {}) {
  const end = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  const start = new Date(end.getTime() - DAYS * 86400000);
  const range = { starting_at: `${day(start)}T00:00:00Z`, ending_at: `${day(end)}T00:00:00Z`, limit: 1000 };
  const report = (path, groups, extra = []) => all(send, path,
    [...Object.entries(range), ...extra, ...groups.map((group) => ['group_by[]', group])], pause);
  const jobs = {
    summaries: ['Active users', all(send, 'summaries', { starting_date: day(start) }, pause)],
    users: ['User activity', all(send, 'users', { starting_date: day(start), limit: 1000 }, pause)],
    costs: ['Cost by user', report('cost', ['actor', 'product'])],
    models: ['Cost by model', report('cost', ['model'])],
    daily: ['Cost per day', report('cost', [], [['time_bucket_width', '1d']])],
    usage: ['Tokens', report('usage', ['actor'])],
  };
  const names = Object.keys(jobs);
  const settled = await Promise.allSettled(names.map((name) => jobs[name][1]));
  const results = {};
  const problems = [];
  settled.forEach((result, index) => {
    if (result.status === 'fulfilled') results[names[index]] = result.value;
    else problems.push({ report: jobs[names[index]][0], message: result.reason.message, status: result.reason.status });
  });
  if (problems.length === names.length) {
    const error = new Error(problems[0].message);
    error.status = problems[0].status;
    throw error;
  }
  return { ...summarize(results), problems, from: day(start), to: day(new Date(end.getTime() - 86400000)), fetched: now.toISOString() };
}

// Whether a key can read the organization's analytics, before it is saved.
async function checkKey(key, { now = new Date(), send = (url) => request(key, url), pause } = {}) {
  const start = day(new Date(now.getTime() - 7 * 86400000));
  await getJson(send, `${BASE}/summaries?starting_date=${start}`, pause);
}

// A spreadsheet must not run a name or address as a formula.
const cell = (value) => {
  const text = String(value ?? '');
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  return /[",\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
};

function csv(org) {
  const columns = [['email', 'Email'], ['name', 'Name'], ['messages', 'Chat messages'],
    ['codeSessions', 'Claude Code sessions'], ['commits', 'Commits'], ['pullRequests', 'Pull requests'],
    ['linesAdded', 'Lines added'], ['coworkSessions', 'Cowork sessions'], ['tokens', 'Tokens'],
    ['cost', 'Cost USD'], ['lastActive', 'Last active']];
  const rows = org.users.map((user) => columns
    .map(([key]) => cell(key === 'cost' ? user.cost.toFixed(2) : user[key])).join(','));
  return `${[columns.map(([, title]) => title).join(','), ...rows].join('\n')}\n`;
}

module.exports = { fetchOrg, checkKey, csv };
