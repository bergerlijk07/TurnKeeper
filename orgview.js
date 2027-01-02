// The Organization tab of the dashboard. HTML only, using the dashboard's styles.
const { escape } = require('./charts');

const SHOWN = 500; // rows in the table; the CSV export has everyone
const short = (n) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)}B` : n >= 1e6 ? `${(n / 1e6).toFixed(1)}M`
  : n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`);
const dollars = (n) => `$${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const known = (value, format = short) => (value === null || value === undefined ? '—' : format(value));
const PRODUCTS = { chat: 'Chat', claude_code: 'Claude Code', cowork: 'Cowork', chat_cowork_unified: 'Chat and Cowork',
  office_agent: 'Claude in Office', claude_in_chrome: 'Claude in Chrome', claude_design: 'Claude Design',
  claude_tag: 'Claude Tag', claude_meetings: 'Claude Meetings', science: 'Claude Science' };

const button = (command, text) => `<a class="button" href="command:turnkeeper.${command}">${text}</a>`;

const stat = (label, value, note) => `<div class="card stat"><div class="muted">${label}</div>`
  + `<div class="big">${escape(value)}</div><div class="muted">${escape(note)}</div></div>`;

function columns(title, rows, format, note) {
  if (!rows.length) return '';
  const max = Math.max(...rows.map(([, value]) => value));
  return `<section class="card"><div class="head"><h3>${title}</h3><span class="muted">${escape(note)}</span></div>`
    + `<div class="columns">${rows.map(([date, value]) => `<div title="${escape(`${date}: ${format(value)}`)}">`
      + `<i class="${value === max && max > 0 ? 'peak' : ''}" style="height:${max > 0 ? (100 * value) / max : 0}%"></i></div>`).join('')}</div>`
    + `<div class="head muted"><span>${escape(rows[0][0])}</span><span>${escape(rows[rows.length - 1][0])}</span></div></section>`;
}

function shares(title, rows, names = {}) {
  const total = rows.reduce((sum, [, value]) => sum + value, 0);
  if (!(total > 0)) return '';
  return `<section class="card"><div class="head"><h3>${title}</h3><span class="muted">cost</span></div>`
    + rows.slice(0, 8).map(([key, value]) => `<div class="project"><div class="head"><span>${escape(names[key] || key)}</span>`
      + `<b>${dollars(value)}</b></div><div class="track"><div class="fill ok" style="width:${(100 * value) / total}%"></div></div></div>`).join('')
    + '</section>';
}

function table(org) {
  const rows = org.users.slice(0, SHOWN).map((user) => `<tr><td><b>${escape(user.email || user.name || user.id)}</b>`
    + `<div class="muted">${escape(user.email ? user.name : '')}</div></td>`
    + [user.messages, user.codeSessions, user.commits, user.pullRequests, user.coworkSessions, user.tokens]
      .map((value) => `<td class="num">${short(value)}</td>`).join('')
    + `<td class="num">${org.cost === null ? '—' : dollars(user.cost)}</td><td>${escape(user.lastActive || '—')}</td></tr>`).join('');
  const more = org.users.length > SHOWN ? `<div class="muted note">Top ${SHOWN} shown. Export CSV for all ${org.users.length}.</div>` : '';
  return `<section class="card list"><div class="head"><h3>Users</h3><span class="muted">${org.users.length} listed, highest cost first</span></div>`
    + '<div class="scroll people"><table><tr><th>User</th><th class="num">Chat messages</th><th class="num">Code sessions</th>'
    + '<th class="num">Commits</th><th class="num">PRs</th><th class="num">Cowork</th><th class="num">Tokens</th>'
    + `<th class="num">Cost</th><th>Last active</th></tr>${rows}</table></div>${more}</section>`;
}

// `view` is { connected, loading, error, data }.
function orgPage(view = {}) {
  const { connected, loading, error, data } = view;
  if (!connected) {
    return '<section class="card hero"><h2>Connect your organization</h2>'
      + '<div>For Claude Enterprise admins. See usage across all users for the last 30 days.</div>'
      + '<div class="muted note">You need an Analytics API key with the <b>read:analytics</b> scope. The primary owner turns on the '
      + 'Analytics API and creates it in claude.ai, under Organization settings, API. The key is kept in VS Code\'s secret storage.</div>'
      + `<div class="note">${button('connectOrg', 'Connect organization')}</div></section>`;
  }
  const actions = `<div class="actionsbar">${button('refreshOrg', 'Refresh')} ${data ? button('exportOrg', 'Export CSV') : ''} `
    + `${button('disconnectOrg', 'Disconnect')}</div>`;
  const problem = error ? `<section class="card hero full"><b>Could not load.</b> <span>${escape(error)}</span></section>` : '';
  if (!data) return `${actions}${problem}${loading ? '<div class="muted">Loading your organization\'s usage…</div>' : ''}`;

  const latest = data.latest || {};
  const failed = data.problems.map((item) => `<div class="muted">${escape(item.report)} is missing: ${escape(item.message)}</div>`).join('');
  return `${actions}
<div class="muted">All users, ${escape(data.from)} to ${escape(data.to)}. ${loading ? 'Refreshing…' : `Loaded ${escape(data.fetched.slice(0, 16).replace('T', ' '))} UTC.`} It is not live.</div>
${problem}${failed ? `<section class="card list">${failed}</section>` : ''}
<h4>People</h4>
<div class="stats">
${stat('Assigned seats', known(latest.seats), 'Now')}
${stat('Active in 30 days', known(latest.monthly), latest.adoption == null ? 'Users' : `${Math.round(latest.adoption)}% of seats`)}
${stat('Active in 7 days', known(latest.weekly), 'Users')}
${stat('Active on the last day', known(latest.daily), latest.date || 'No data')}
</div>
<h4>Usage, all users</h4>
<div class="stats">
${stat('Cost', known(data.cost, dollars), data.unassigned > 0 ? `${dollars(data.unassigned)} not tied to a person` : 'After discounts')}
${stat('Tokens', known(data.tokens), 'All token types')}
${stat('Chat messages', known(data.messages), 'claude.ai')}
${stat('Claude Code sessions', known(data.codeSessions), `${known(data.linesAdded)} lines added`)}
${stat('Commits', known(data.commits), `${known(data.pullRequests)} pull requests`)}
${stat('Cowork sessions', known(data.coworkSessions), 'Summed per user')}
</div>
<div class="note"></div>
${columns('Active users per day', data.activeByDay, (n) => `${n} users`, '')}
<div class="note"></div>
${columns('Cost per day', data.costByDay, dollars, 'days with no cost are left out')}
<div class="pair">${shares('Cost by product', data.products, PRODUCTS)}${shares('Cost by model', data.models)}</div>
${table(data)}
<div class="muted note">On seat-based Enterprise plans, cost and token reports cover usage credits only. Figures can change for a few days.</div>`;
}

module.exports = { orgPage };
